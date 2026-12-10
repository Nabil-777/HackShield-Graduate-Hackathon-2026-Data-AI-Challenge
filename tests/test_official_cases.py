"""Automated tests for CLM-DEMO-001 and the 4 official synthetic cases (CLM-SYN-001..004)."""

from __future__ import annotations

import json

from vericlaim.orchestrator import DEFAULT_SCHEMA_PATH, REPO_ROOT, run_claim
from vericlaim.rag.citation_validator import validate_citations


def test_sample_demo_claim_end_to_end() -> None:
    claim_path = REPO_ROOT / "data" / "sample-claim" / "claim.json"
    raw = json.loads(claim_path.read_text(encoding="utf-8"))
    res = run_claim(raw, base_dir=claim_path.parent)

    res.evidence_store.validate_json_contract(DEFAULT_SCHEMA_PATH)
    assert res.decision.decision == "covered"
    assert res.decision.route == "automatic"
    assert res.decision.fraud_risk == "low"
    assert res.decision.eligible_amount_eur == 1550.0
    assert "C-01" in res.decision.citations
    assert "C-05" in res.decision.citations

    report = validate_citations(
        res.evidence_store, res.decision.citations, res.decision.decision, res.decision.route
    )
    assert report.referential_valid
    assert report.preconditions_met


def test_four_official_synthetic_cases_match_expected_results() -> None:
    syn_dir = REPO_ROOT / "data" / "synthetic-dataset"
    claims = json.loads((syn_dir / "claims.json").read_text(encoding="utf-8"))
    expected = {
        rec["claim_id"]: rec
        for rec in json.loads((syn_dir / "expected-results.json").read_text(encoding="utf-8"))
    }

    assert len(claims) == 4
    for raw_claim in claims:
        res = run_claim(raw_claim, base_dir=syn_dir)
        res.evidence_store.validate_json_contract(DEFAULT_SCHEMA_PATH)

        exp = expected[res.decision.claim_id]
        assert res.decision.coverage_decision == exp["coverage_decision"], res.decision.claim_id
        assert res.decision.route == exp["route"], res.decision.claim_id
        assert res.decision.fraud_risk == exp["fraud_risk"], res.decision.claim_id
        for req_cit in exp["required_citations"]:
            assert req_cit in res.decision.citations, f"{res.decision.claim_id} missing {req_cit}"

        report = validate_citations(
            res.evidence_store, res.decision.citations, res.decision.decision, res.decision.route
        )
        assert report.referential_valid
        assert report.preconditions_met

        if res.decision.claim_id == "CLM-SYN-001":
            assert res.decision.eligible_amount_eur == 1550.0
        if res.decision.claim_id == "CLM-SYN-003":
            # Guardrail: never claim high fraud score proves fraud
            assert "preuve de fraude" in res.decision.explanation.lower() or "pas" in res.decision.explanation.lower()
