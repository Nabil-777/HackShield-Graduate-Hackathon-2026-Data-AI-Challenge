"""FastAPI endpoint tests verifying health, official claim evaluation, and path traversal guard."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from api.main import app
from vericlaim.orchestrator import REPO_ROOT

client = TestClient(app)


def test_api_health_and_official_cases() -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

    cases = client.get("/official-cases")
    assert cases.status_code == 200
    assert len(cases.json()) == 5


def test_api_evaluate_claim_and_reject_path_traversal() -> None:
    claims = json.loads(
        (REPO_ROOT / "data" / "synthetic-dataset" / "claims.json").read_text(encoding="utf-8")
    )
    resp = client.post(
        "/claims/evaluate",
        json={"claim": claims[0], "base_subdir": "data/synthetic-dataset"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["decision"]["decision"] == "covered"
    assert body["decision"]["eligible_amount_eur"] == 1550.0

    bad = client.post(
        "/claims/evaluate",
        json={"claim": claims[0], "base_subdir": "../../etc"},
    )
    assert bad.status_code == 400


def test_webapp_and_scenario_endpoints() -> None:
    home = client.get("/")
    assert home.status_code == 200
    assert "VeriClaim" in home.text

    previews = client.get("/api/cases-preview")
    assert previews.status_code == 200
    cases = previews.json()
    assert len(cases) == 5

    scen = client.post(
        "/api/evaluate-scenario",
        json={
            "claim": cases[0]["claim"],
            "base_subdir": cases[0]["base_subdir"],
            "perturbations": {"hallucinate_llm": True},
        },
    )
    assert scen.status_code == 200
    body = scen.json()
    assert body["blind_arbiter_verified"] is True
    assert "citation_invalid" in body["result"]["decision"]["error_states"]
    assert "ev-invented-999" not in body["result"]["decision"]["citations"]
