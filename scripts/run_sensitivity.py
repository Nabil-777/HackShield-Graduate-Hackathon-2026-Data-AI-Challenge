"""Weight & Threshold Sensitivity Analysis over the Frozen Hidden Test (N=300).

Sweeps Noisy-OR fraud signal weights (x0.75, x1.00, x1.25) and fraud review thresholds
(0.50, 0.55, 0.60) on the frozen N=300 benchmark to quantify decision stability.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from sklearn.metrics import accuracy_score, f1_score

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

os.environ["VERICLAIM_VISION"] = "heuristic"

import vericlaim.fraud as fraud_mod
from scripts.generate_cases import BENCH_DIR
from vericlaim.arbiter import arbitrate
from vericlaim.consistency import audit_consistency
from vericlaim.orchestrator import run_claim
from vericlaim.rag.contract_reasoner import parse_contract_markdown
from vericlaim.schemas import EvidenceStore

EXTENDED_CONTRACT_PATH = REPO_ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-extended.md"
SENSITIVITY_OUT = REPO_ROOT / "results" / "eval" / "sensitivity.json"


def run_sensitivity() -> dict[str, Any]:
    bench = json.loads((BENCH_DIR / "vericlaim_400.json").read_text(encoding="utf-8"))
    policies_path = BENCH_DIR / "policies.json"
    clauses = parse_contract_markdown(EXTENDED_CONTRACT_PATH)
    hidden = [c for c in bench["records"] if c["split"] == "hidden_test"]

    phash_db: dict[str, str] = {}
    run_claim(
        bench["anchor"]["claim"],
        base_dir=BENCH_DIR,
        policies_path=policies_path,
        clauses_override=clauses,
        known_phashes=phash_db,
    )

    # Extract EvidenceStore + upstream errors once (Boundary 1 is invariant to fraud weights/threshold)
    cached: list[tuple[EvidenceStore, list[Any], dict[str, Any]]] = []
    for rec in hidden:
        res = run_claim(
            rec["claim"],
            base_dir=BENCH_DIR,
            policies_path=policies_path,
            clauses_override=clauses,
            known_phashes=dict(phash_db),
        )
        upstream_errs = [s_err for step in res.trace if step.step_name in {
            "intake_validation", "image_agent", "document_agent"
        } for s_err in step.error_states]
        cached.append((res.evidence_store, upstream_errs, rec["label"]))

    orig_weights = dict(fraud_mod._SIGNAL_WEIGHTS)
    scales = [0.75, 1.0, 1.25]
    thresholds = [0.50, 0.55, 0.60]

    def _eval_grid(scale: float, thr: float) -> tuple[list[str], list[str], list[int], list[float]]:
        scaled = {k: round(min(0.98, max(0.05, v * scale)), 4) for k, v in orig_weights.items()}
        fraud_mod._SIGNAL_WEIGHTS = scaled
        decs: list[str] = []
        routes: list[str] = []
        fraud_flags: list[int] = []
        scores: list[float] = []
        try:
            for base_store, up_errs, _ in cached:
                st = base_store.model_copy(deep=True)
                cons, findings = audit_consistency(st)
                st.consistency = cons
                fe = fraud_mod.evaluate_fraud(st, findings, scorer_mode="noisy_or", review_threshold=thr)
                st.fraud = fe.section
                dec, _, _ = arbitrate(
                    st,
                    fraud_risk=fe.risk_band,
                    fraud_details=fe.details,
                    upstream_errors=up_errs,
                    fraud_threshold=thr,
                )
                decs.append(dec.decision)
                routes.append(dec.route)
                fraud_flags.append(1 if dec.route == "fraud_review" else 0)
                scores.append(float(dec.fraud_score))
        finally:
            fraud_mod._SIGNAL_WEIGHTS = orig_weights
        return decs, routes, fraud_flags, scores

    y_dec = [lbl["coverage_decision"] for _, _, lbl in cached]
    y_fraud = [int(lbl["is_fraud"]) for _, _, lbl in cached]

    base_decs, base_routes, _, _ = _eval_grid(1.0, 0.55)
    rows: list[dict[str, Any]] = []
    for sc in scales:
        for thr in thresholds:
            decs, routes, fflags, scores = _eval_grid(sc, thr)
            dec_changed = sum(1 for a, b in zip(base_decs, decs) if a != b)
            route_changed = sum(1 for a, b in zip(base_routes, routes) if a != b)
            pos_scores = [s for s, y in zip(scores, y_fraud) if y == 1]
            neg_scores = [s for s, y in zip(scores, y_fraud) if y == 0]
            rows.append(
                {
                    "weight_scale": sc,
                    "fraud_threshold": thr,
                    "is_baseline": sc == 1.0 and thr == 0.55,
                    "decision_accuracy": round(float(accuracy_score(y_dec, decs)), 4),
                    "fraud_f1": round(float(f1_score(y_fraud, fflags, zero_division=0)), 4),
                    "human_review_rate": round(
                        sum(1 for r in routes if r in {"human_review", "fraud_review"}) / len(routes), 4
                    ),
                    "mean_score_fraud": round(sum(pos_scores) / max(1, len(pos_scores)), 4),
                    "mean_score_legit": round(sum(neg_scores) / max(1, len(neg_scores)), 4),
                    "decisions_changed_vs_baseline": dec_changed,
                    "routes_changed_vs_baseline": route_changed,
                    "stability_pct": round((1.0 - route_changed / len(routes)) * 100.0, 2),
                }
            )

    payload = {
        "n_cases": len(cached),
        "baseline": {"weight_scale": 1.0, "fraud_threshold": 0.55},
        "max_decision_accuracy": max(r["decision_accuracy"] for r in rows),
        "min_decision_accuracy": min(r["decision_accuracy"] for r in rows),
        "max_decisions_changed": max(r["decisions_changed_vs_baseline"] for r in rows),
        "max_routes_changed": max(r["routes_changed_vs_baseline"] for r in rows),
        "grid": rows,
    }
    SENSITIVITY_OUT.parent.mkdir(parents=True, exist_ok=True)
    SENSITIVITY_OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    res = run_sensitivity()
    print(f"Sensitivity sweep complete (N={res['n_cases']}):")
    print(f"  Accuracy range: {res['min_decision_accuracy']*100:.2f}% - {res['max_decision_accuracy']*100:.2f}%")
    print(f"  Max decisions flipped: {res['max_decisions_changed']}/{res['n_cases']} | Max routes flipped: {res['max_routes_changed']}/{res['n_cases']}")
    for r in res["grid"]:
        tag = " [BASELINE]" if r["is_baseline"] else ""
        print(
            f"  scale={r['weight_scale']:.2f} thr={r['fraud_threshold']:.2f} | "
            f"acc={r['decision_accuracy']*100:.2f}% f1={r['fraud_f1']:.3f} rev={r['human_review_rate']*100:.1f}% "
            f"changed={r['decisions_changed_vs_baseline']} dec / {r['routes_changed_vs_baseline']} route{tag}"
        )
