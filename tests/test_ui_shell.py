from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


def test_new_shell_and_legacy_ui_are_served() -> None:
    root = client.get("/")
    assert root.status_code == 200
    assert "/static/js/main.js" in root.text
    assert client.get("/static/js/main.js").status_code == 200
    assert client.get("/static/assets/icons/sprite.svg").status_code == 200
    legacy = client.get("/static/legacy/index.html")
    assert legacy.status_code == 200
    assert "/static/legacy/app.js" in legacy.text


def test_score_distribution_matches_frozen_threshold_counts() -> None:
    resp = client.get("/api/eval-score-distribution")
    assert resp.status_code == 200
    dist = resp.json()
    edges = dist["bin_edges"]
    genuine, fraud = dist["counts"]["genuine"], dist["counts"]["fraud"]
    assert len(edges) == len(genuine) + 1 == len(fraud) + 1
    k = edges.index(0.55)
    assert sum(fraud[k:]) == 58  # detected at the shipped 0.55 threshold
    assert sum(genuine[k:]) == 16  # false alarms
    assert sum(fraud) == dist["n_fraud"] and sum(genuine) == dist["n_genuine"]
