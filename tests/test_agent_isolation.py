"""Agent isolation & parallel orchestration: one crashing agent must not sink the claim."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import vericlaim.orchestrator as orch
from vericlaim.agents.base import AgentSpec, run_modal_agents
from vericlaim.schemas import ErrorState

REPO = Path(__file__).resolve().parent.parent
DATASET = REPO / "data" / "synthetic-dataset"


def _syn_claim(claim_id: str) -> dict:
    claims = json.loads((DATASET / "claims.json").read_text(encoding="utf-8"))
    claims = claims if isinstance(claims, list) else claims.get("claims", claims)
    return next(c for c in claims if c.get("claim_id") == claim_id)


@pytest.fixture(autouse=True)
def _heuristic_vision(monkeypatch):
    monkeypatch.setenv("VERICLAIM_VISION", "heuristic")


def test_crashing_document_agent_routes_to_human_review(monkeypatch):
    def boom(_attachments):
        raise RuntimeError("corrupt PDF stream")

    monkeypatch.setattr(orch, "run_document_agent", boom)
    result = orch.run_claim(_syn_claim("CLM-SYN-001"), base_dir=DATASET)

    doc_step = next(s for s in result.trace if s.step_name == "document_agent")
    assert doc_step.status == "error"
    assert ErrorState.EXTRACTION_FAILED in doc_step.error_states
    assert any("corrupt PDF stream" in n for n in doc_step.notes)
    # The claim still completes, is not auto-paid, and every citation still exists.
    assert result.decision.route == "human_review"
    assert result.decision.needs_human_review is True
    ids = {e.evidence_id for e in result.evidence_store.evidences}
    assert all(c in ids for c in result.decision.evidence_ids)


@pytest.mark.parametrize("claim_id", ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"])
def test_parallel_matches_sequential(monkeypatch, claim_id):
    raw = _syn_claim(claim_id)
    monkeypatch.setenv("VERICLAIM_PARALLEL", "0")
    seq = orch.run_claim(raw, base_dir=DATASET)
    monkeypatch.setenv("VERICLAIM_PARALLEL", "1")
    par = orch.run_claim(raw, base_dir=DATASET)

    assert [e.evidence_id for e in par.evidence_store.evidences] == [
        e.evidence_id for e in seq.evidence_store.evidences
    ]
    assert par.decision.model_dump(exclude={"confidence"}) == seq.decision.model_dump(exclude={"confidence"})
    assert [s.step_name for s in par.trace] == [s.step_name for s in seq.trace]


def test_run_modal_agents_keeps_registration_order():
    import time

    def slow():
        time.sleep(0.05)
        return [], []

    runs = run_modal_agents(
        [AgentSpec("slow", slow), AgentSpec("fast", lambda: ([], []))], parallel=True
    )
    assert [r.name for r in runs] == ["slow", "fast"]
    assert all(r.step.status == "ok" for r in runs)
