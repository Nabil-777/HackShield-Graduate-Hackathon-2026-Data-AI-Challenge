"""Tests for the Two-Tier Citation Validator and LLM hallucination rejection / retry fallback."""

from __future__ import annotations

import json

from vericlaim.arbiter import arbitrate
from vericlaim.orchestrator import REPO_ROOT, run_claim
from vericlaim.rag.citation_validator import validate_citations
from vericlaim.schemas import DecisionOutput, ErrorState, EvidenceStore


class AlwaysHallucinatingExplainer:
    def generate_explanation(
        self,
        store: EvidenceStore,
        draft_decision: DecisionOutput,
    ) -> tuple[str, list[str]]:
        return "Couverture validee selon preuve inventee.", ["ev-invented-hallucination-99", "C-99"]


class RecoverOnSecondAttemptExplainer:
    def __init__(self) -> None:
        self.calls = 0

    def generate_explanation(
        self,
        store: EvidenceStore,
        draft_decision: DecisionOutput,
    ) -> tuple[str, list[str]]:
        self.calls += 1
        if self.calls == 1:
            return "Premiere tentative avec fausse preuve.", ["ev-fake-id"]
        return "Collision validee avec citations verifiees.", list(draft_decision.citations)


def test_hallucinated_citations_are_rejected_and_fallback_stays_100_percent_valid() -> None:
    claim_path = REPO_ROOT / "data" / "sample-claim" / "claim.json"
    raw = json.loads(claim_path.read_text(encoding="utf-8"))
    base_res = run_claim(raw, base_dir=claim_path.parent)

    decision, precond_met, regens = arbitrate(
        base_res.evidence_store,
        fraud_risk="low",
        explainer=AlwaysHallucinatingExplainer(),
        max_llm_retries=2,
    )

    assert regens == 2
    assert ErrorState.CITATION_INVALID in decision.error_states
    assert "ev-invented-hallucination-99" not in decision.citations
    assert "C-99" not in decision.citations
    assert precond_met is True

    report = validate_citations(
        base_res.evidence_store, decision.citations, decision.decision, decision.route
    )
    assert report.referential_valid is True
    assert report.invalid_ids == []


def test_explainer_recovers_on_retry_after_initial_invalid_citation() -> None:
    claim_path = REPO_ROOT / "data" / "sample-claim" / "claim.json"
    raw = json.loads(claim_path.read_text(encoding="utf-8"))
    base_res = run_claim(raw, base_dir=claim_path.parent)

    explainer = RecoverOnSecondAttemptExplainer()
    decision, precond_met, regens = arbitrate(
        base_res.evidence_store,
        fraud_risk="low",
        explainer=explainer,
        max_llm_retries=2,
    )

    assert explainer.calls == 2
    assert regens == 1
    assert ErrorState.CITATION_INVALID in decision.error_states
    assert decision.explanation == "Collision validee avec citations verifiees."
    assert precond_met is True
