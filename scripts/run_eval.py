"""Rigorous Evaluation Runner: Dev(100) calibration -> Frozen Hidden-Test(300) + Bootstrap 95% CIs + OOD-25."""

from __future__ import annotations

import json
import os
from collections import Counter
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
)

from scripts.build_ood_suite import OOD_DIR, build_ood_suite
from scripts.generate_cases import BENCH_DIR, generate_benchmark
from scripts.unavailability import run_unavailability_scenarios
from vericlaim.consistency import audit_consistency
from vericlaim.fraud import FEATURE_NAMES, CalibratedLogisticFraudScorer, extract_fraud_features
from vericlaim.orchestrator import DEFAULT_SCHEMA_PATH, REPO_ROOT, run_claim
from vericlaim.rag.citation_validator import validate_citations
from vericlaim.rag.contract_reasoner import parse_contract_markdown
from vericlaim.schemas import DecisionOutput, EvidenceStore

# Benchmark images are synthetic drawings (not photographs): use the deterministic heuristic
# vision backend. The YOLO model is evaluated separately on VehiDE (see models/vehide_metrics.json).
os.environ["VERICLAIM_VISION"] = "heuristic"

EVAL_OUT_DIR = REPO_ROOT / "results" / "eval"
EXTENDED_CONTRACT_PATH = REPO_ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-extended.md"


class FaultInjectedCitationExplainer:
    """Fault-injection harness: injects invented citations on 1/7 (14.3%) of calls to stress-test CitationValidator."""

    def __init__(self, period: int = 7) -> None:
        self.period = period
        self.counter = 0

    def generate_explanation(
        self,
        store: EvidenceStore,
        draft_decision: DecisionOutput,
    ) -> tuple[str, list[str]]:
        self.counter += 1
        if self.counter % self.period == 1:
            return "Explication avec citation invalide injectee.", ["ev-injected-fault-id", "C-99"]
        return f"[Validated] {draft_decision.explanation}", list(draft_decision.citations)


def _bootstrap_ci(
    y_true: list[Any],
    y_pred: list[Any],
    metric_fn: Any,
    n_boot: int = 1000,
    seed: int = 42,
) -> list[float]:
    """Compute 95% percentile bootstrap confidence interval [low, high]."""
    rng = np.random.default_rng(seed)
    n = len(y_true)
    arr_t = np.asarray(y_true)
    arr_p = np.asarray(y_pred)
    vals: list[float] = []
    for _ in range(n_boot):
        idx = rng.integers(0, n, size=n)
        bt, bp = arr_t[idx], arr_p[idx]
        if len(np.unique(bt)) < 2 and metric_fn in (roc_auc_score, average_precision_score):
            continue
        vals.append(float(metric_fn(bt, bp)))
    if not vals:
        return [0.0, 0.0]
    low, high = np.percentile(vals, [2.5, 97.5])
    return [round(float(low), 4), round(float(high), 4)]


def _fit_ml_fraud_on_dev(
    dev_records: list[dict[str, Any]],
    anchor: dict[str, Any],
    policies_path: Path,
    clauses: list[Any],
) -> CalibratedLogisticFraudScorer:
    phash_db: dict[str, str] = {}
    run_claim(anchor["claim"], base_dir=BENCH_DIR, policies_path=policies_path, clauses_override=clauses, known_phashes=phash_db)

    X_rows: list[list[float]] = []
    y_rows: list[int] = []
    for rec in dev_records:
        res = run_claim(
            rec["claim"],
            base_dir=BENCH_DIR,
            policies_path=policies_path,
            clauses_override=clauses,
            known_phashes=dict(phash_db),
        )
        _, findings = audit_consistency(res.evidence_store)
        feats = extract_fraud_features(res.evidence_store, findings)
        X_rows.append([feats[k] for k in FEATURE_NAMES])
        y_rows.append(int(rec["label"]["is_fraud"]))

    X = np.asarray(X_rows, dtype=np.float64)
    y = np.asarray(y_rows, dtype=np.int32)
    clf = LogisticRegression(C=1.5, class_weight="balanced", random_state=42)
    clf.fit(X, y)
    weights = {name: round(float(w), 4) for name, w in zip(FEATURE_NAMES, clf.coef_[0])}
    intercept = round(float(clf.intercept_[0]), 4)
    return CalibratedLogisticFraudScorer(weights=weights, intercept=intercept)


def _evaluate_split(
    records: list[dict[str, Any]],
    base_dir: Path,
    policies_path: Path,
    clauses: list[Any],
    *,
    anchor: dict[str, Any] | None = None,
    scorer_mode: str = "calibrated_ml",
    ml_scorer: CalibratedLogisticFraudScorer | None = None,
    explainer: Any = None,
    compute_ci: bool = False,
    reliability: dict[str, Any] | None = None,
) -> dict[str, Any]:
    phash_db: dict[str, str] = {}
    if anchor is not None:
        run_claim(anchor["claim"], base_dir=base_dir, policies_path=policies_path, clauses_override=clauses, known_phashes=phash_db)

    y_true_dec: list[str] = []
    y_pred_dec: list[str] = []
    y_true_route: list[str] = []
    y_pred_route: list[str] = []
    y_true_fraud: list[int] = []
    y_score_fraud: list[float] = []
    y_pred_fraud: list[int] = []

    latencies: list[float] = []
    step_latencies: dict[str, list[float]] = {}
    step_statuses: dict[str, Counter[str]] = {}
    step_errors: dict[str, Counter[str]] = {}
    valid_citations_count = 0
    precond_met_count = 0
    schema_errors = 0
    total_regens = 0
    examples: dict[str, list[dict[str, Any]]] = {
        "correct": [],
        "false_positive": [],
        "false_negative": [],
        "other_error": [],
    }

    for rec in records:
        scen_name = rec.get("scenario") or rec.get("name", "case")
        res = run_claim(
            rec["claim"],
            base_dir=base_dir,
            policies_path=policies_path,
            clauses_override=clauses,
            schema_path=DEFAULT_SCHEMA_PATH,
            known_phashes=dict(phash_db),
            fraud_scorer_mode=scorer_mode,  # type: ignore[arg-type]
            ml_scorer=ml_scorer,
            explainer=explainer,
        )
        latencies.append(res.total_duration_ms)
        total_regens += res.regenerations
        for step in res.trace:
            step_latencies.setdefault(step.step_name, []).append(step.duration_ms)
            if reliability is not None:
                step_statuses.setdefault(step.step_name, Counter())[step.status] += 1
                step_errors.setdefault(step.step_name, Counter()).update(
                    {error.value for error in step.error_states}
                )

        try:
            res.evidence_store.validate_json_contract(DEFAULT_SCHEMA_PATH)
        except Exception:
            schema_errors += 1

        cit_rep = validate_citations(
            res.evidence_store, res.decision.citations, res.decision.decision, res.decision.route
        )
        if cit_rep.referential_valid:
            valid_citations_count += 1
        if cit_rep.preconditions_met:
            precond_met_count += 1

        lbl = rec["label"]
        y_true_dec.append(lbl["coverage_decision"])
        y_pred_dec.append(res.decision.coverage_decision)
        y_true_route.append(lbl["route"])
        y_pred_route.append(res.decision.route)
        y_true_fraud.append(int(lbl["is_fraud"]))
        y_score_fraud.append(res.decision.fraud_score)
        pred_fraud_flag = 1 if res.decision.route == "fraud_review" else 0
        y_pred_fraud.append(pred_fraud_flag)

        summary_item = {
            "claim_id": res.decision.claim_id,
            "scenario": scen_name,
            "expected_decision": lbl["coverage_decision"],
            "predicted_decision": res.decision.coverage_decision,
            "expected_route": lbl["route"],
            "predicted_route": res.decision.route,
            "fraud_score": res.decision.fraud_score,
            "citations": res.decision.citations,
        }
        if int(lbl["is_fraud"]) == 1 and pred_fraud_flag == 0:
            if len(examples["false_negative"]) < 5:
                examples["false_negative"].append(summary_item)
        elif int(lbl["is_fraud"]) == 0 and pred_fraud_flag == 1:
            if len(examples["false_positive"]) < 5:
                examples["false_positive"].append(summary_item)
        elif res.decision.coverage_decision == lbl["coverage_decision"] and res.decision.route == lbl["route"]:
            if len(examples["correct"]) < 5:
                examples["correct"].append(summary_item)
        else:
            if len(examples["other_error"]) < 5:
                examples["other_error"].append(summary_item)

    n = len(records)
    n_fraud_pos = sum(y_true_fraud)
    dec_labels = ["covered", "not_covered", "undetermined"]
    route_labels = ["automatic", "human_review", "fraud_review"]
    human_review_count = sum(1 for r in y_pred_route if r in {"human_review", "fraud_review"})

    if reliability is not None:
        for name, statuses in step_statuses.items():
            total = sum(statuses.values())
            counts = {status: statuses[status] for status in ("ok", "degraded", "error")}
            reliability[name] = {
                "counts": counts,
                "rates": {status: round(count / total, 4) for status, count in counts.items()},
                "error_states": dict(sorted(step_errors[name].items(), key=lambda item: (-item[1], item[0]))),
            }

    cis: dict[str, list[float]] = {}
    if compute_ci:
        cis = {
            "decision_accuracy_ci95": _bootstrap_ci(y_true_dec, y_pred_dec, accuracy_score),
            "route_accuracy_ci95": _bootstrap_ci(y_true_route, y_pred_route, accuracy_score),
            "fraud_precision_ci95": _bootstrap_ci(
                y_true_fraud, y_pred_fraud, lambda t, p: precision_score(t, p, zero_division=0)
            ),
            "fraud_recall_ci95": _bootstrap_ci(
                y_true_fraud, y_pred_fraud, lambda t, p: recall_score(t, p, zero_division=0)
            ),
            "fraud_f1_ci95": _bootstrap_ci(
                y_true_fraud, y_pred_fraud, lambda t, p: f1_score(t, p, zero_division=0)
            ),
            "fraud_roc_auc_ci95": _bootstrap_ci(y_true_fraud, y_score_fraud, roc_auc_score),
            "fraud_pr_auc_ci95": _bootstrap_ci(y_true_fraud, y_score_fraud, average_precision_score),
        }

    return {
        "n_cases": n,
        "n_fraud_positives": n_fraud_pos,
        "scorer_mode": scorer_mode,
        "decision_accuracy": round(float(accuracy_score(y_true_dec, y_pred_dec)), 4),
        "decision_macro_f1": round(float(f1_score(y_true_dec, y_pred_dec, average="macro")), 4),
        "route_accuracy": round(float(accuracy_score(y_true_route, y_pred_route)), 4),
        "human_review_rate": round(human_review_count / max(1, n), 4),
        "fraud_precision": round(float(precision_score(y_true_fraud, y_pred_fraud, zero_division=0)), 4),
        "fraud_recall": round(float(recall_score(y_true_fraud, y_pred_fraud, zero_division=0)), 4),
        "fraud_f1": round(float(f1_score(y_true_fraud, y_pred_fraud, zero_division=0)), 4),
        "fraud_roc_auc": round(float(roc_auc_score(y_true_fraud, y_score_fraud)), 4),
        "fraud_pr_auc": round(float(average_precision_score(y_true_fraud, y_score_fraud)), 4),
        "bootstrap_ci95": cis,
        "citation_valid_rate": round(valid_citations_count / max(1, n), 4),
        "citation_precondition_support_rate": round(precond_met_count / max(1, n), 4),
        "schema_errors": schema_errors,
        "citation_regenerations": total_regens,
        "latency_mean_ms": round(float(np.mean(latencies)), 2),
        "latency_p95_ms": round(float(np.percentile(latencies, 95)), 2),
        "per_step_mean_ms": {
            k: round(float(np.mean(v)), 3) for k, v in step_latencies.items()
        },
        "measured_api_cost_eur_per_claim": 0.0,
        "decision_confusion_matrix": {
            "labels": dec_labels,
            "matrix": confusion_matrix(y_true_dec, y_pred_dec, labels=dec_labels).tolist(),
        },
        "route_confusion_matrix": {
            "labels": route_labels,
            "matrix": confusion_matrix(y_true_route, y_pred_route, labels=route_labels).tolist(),
        },
        "examples": examples,
        "_raw_curves": {
            "y_true_fraud": y_true_fraud,
            "y_score_fraud": y_score_fraud,
        },
    }


def _save_plots(hidden_metrics: dict[str, Any], plots_dir: Path) -> None:
    plots_dir.mkdir(parents=True, exist_ok=True)
    n = hidden_metrics["n_cases"]

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5))
    for ax, key, title in (
        (axes[0], "decision_confusion_matrix", f"Decision Confusion Matrix (Hidden Test, N={n})"),
        (axes[1], "route_confusion_matrix", f"Routing Confusion Matrix (Hidden Test, N={n})"),
    ):
        cm_info = hidden_metrics[key]
        mat = np.asarray(cm_info["matrix"])
        labels = cm_info["labels"]
        im = ax.imshow(mat, cmap="Blues")
        ax.set_xticks(range(len(labels)), labels=labels, rotation=20)
        ax.set_yticks(range(len(labels)), labels=labels)
        ax.set_xlabel("Predicted")
        ax.set_ylabel("Expected")
        ax.set_title(title, fontsize=10, fontweight="bold")
        for r in range(mat.shape[0]):
            for c in range(mat.shape[1]):
                ax.text(c, r, str(mat[r, c]), ha="center", va="center", color="#111")
        fig.colorbar(im, ax=ax, fraction=0.046)
    fig.tight_layout()
    fig.savefig(plots_dir / "confusion_matrices.png", dpi=160)
    plt.close(fig)

    raw = hidden_metrics["_raw_curves"]
    y_true = np.asarray(raw["y_true_fraud"])
    y_score = np.asarray(raw["y_score_fraud"])
    prec, rec, _ = precision_recall_curve(y_true, y_score)

    thresholds = np.linspace(0.15, 0.85, 29)
    f1s = [f1_score(y_true, (y_score >= t).astype(int), zero_division=0) for t in thresholds]

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    axes[0].plot(rec, prec, color="#1d4ed8", lw=2.2, label=f"PR-AUC = {hidden_metrics['fraud_pr_auc']:.3f}")
    axes[0].set_xlabel("Recall")
    axes[0].set_ylabel("Precision")
    axes[0].set_title(f"Fraud Precision-Recall Curve (N={n}, Pos={hidden_metrics['n_fraud_positives']})", fontsize=10, fontweight="bold")
    axes[0].grid(alpha=0.3)
    axes[0].legend()

    axes[1].plot(thresholds, f1s, color="#047857", lw=2.2, label="Fraud F1 vs Threshold")
    axes[1].axvline(0.55, color="#dc2626", ls="--", label="Selected Threshold (0.55)")
    axes[1].set_xlabel("Fraud Review Threshold")
    axes[1].set_ylabel("F1 Score")
    axes[1].set_title("Fraud Threshold Calibration Curve", fontsize=10, fontweight="bold")
    axes[1].grid(alpha=0.3)
    axes[1].legend()

    fig.tight_layout()
    fig.savefig(plots_dir / "fraud_pr_threshold_curve.png", dpi=160)
    plt.close(fig)


def run_full_evaluation() -> dict[str, Any]:
    """Run unbiased Dev(100)->Hidden(300) evaluation with 95% Bootstrap CIs + OOD(25) adversarial suite."""
    ds_file = BENCH_DIR / "vericlaim_400.json"
    ds = json.loads(ds_file.read_text(encoding="utf-8")) if ds_file.exists() else generate_benchmark()

    policies_path = BENCH_DIR / "policies.json"
    clauses = parse_contract_markdown(EXTENDED_CONTRACT_PATH)
    dev_records = [r for r in ds["records"] if r["split"] == "dev"]
    hidden_records = [r for r in ds["records"] if r["split"] == "hidden_test"]
    anchor = ds["anchor"]

    ml_scorer = _fit_ml_fraud_on_dev(dev_records, anchor, policies_path, clauses)

    agent_reliability: dict[str, dict[str, Any]] = {
        "hidden_test_primary": {},
        "ood_adversarial_25": {},
    }
    ablation_noisy_or = _evaluate_split(
        hidden_records, BENCH_DIR, policies_path, clauses, anchor=anchor, scorer_mode="noisy_or",
        ml_scorer=None, compute_ci=True, reliability=agent_reliability["hidden_test_primary"],
    )
    ablation_calibrated_ml = _evaluate_split(
        hidden_records, BENCH_DIR, policies_path, clauses, anchor=anchor, scorer_mode="calibrated_ml", ml_scorer=ml_scorer, compute_ci=True
    )
    ablation_fault_guard = _evaluate_split(
        hidden_records,
        BENCH_DIR,
        policies_path,
        clauses,
        anchor=anchor,
        scorer_mode="noisy_or",
        ml_scorer=None,
        explainer=FaultInjectedCitationExplainer(period=7),
        compute_ci=False,
    )

    # Out-of-Distribution 25-case edge/adversarial suite (evaluated on shipped default Noisy-OR)
    ood_cases = build_ood_suite()
    ood_metrics = _evaluate_split(
        ood_cases,
        OOD_DIR,
        OOD_DIR / "policies.json",
        clauses,
        anchor=None,
        scorer_mode="noisy_or",
        ml_scorer=None,
        compute_ci=False,
        reliability=agent_reliability["ood_adversarial_25"],
    )

    _save_plots(ablation_noisy_or, EVAL_OUT_DIR / "plots")

    for d in (ablation_noisy_or, ablation_calibrated_ml, ablation_fault_guard, ood_metrics):
        d.pop("_raw_curves", None)

    report = {
        "protocol": {
            "total_generated": len(ds["records"]),
            "dev_split_size": len(dev_records),
            "frozen_hidden_test_size": len(hidden_records),
            "ood_adversarial_suite_size": len(ood_cases),
            "contract_clauses_count": len(clauses),
            "bootstrap_iterations": 1000,
            "shipped_default_scorer": "noisy_or",
            "ml_calibrated_weights": ml_scorer.weights,
            "ml_calibrated_intercept": ml_scorer.intercept,
        },
        "hidden_test_primary": ablation_noisy_or,
        "ood_adversarial_25": ood_metrics,
        "ablations": {
            "A_deterministic_noisy_or": ablation_noisy_or,
            "B_hybrid_calibrated_ml": ablation_calibrated_ml,
            "C_fault_injection_citation_guard": ablation_fault_guard,
        },
        "agent_reliability": agent_reliability,
        "unavailability": run_unavailability_scenarios(),
    }

    EVAL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    (EVAL_OUT_DIR / "metrics.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    p = ablation_noisy_or
    ci = p["bootstrap_ci95"]
    print("=" * 88)
    print(f"VeriClaim Frozen Hidden-Test (N={p['n_cases']}, Fraud Positives={p['n_fraud_positives']}) + 95% Bootstrap CI")
    print("=" * 88)
    print(f"Decision Accuracy   : {p['decision_accuracy']*100:.2f}%  95% CI {[round(x*100,1) for x in ci['decision_accuracy_ci95']]}%")
    print(f"Route Accuracy      : {p['route_accuracy']*100:.2f}%  95% CI {[round(x*100,1) for x in ci['route_accuracy_ci95']]}% (Review Rate: {p['human_review_rate']*100:.1f}%)")
    print(f"Fraud F1            : {p['fraud_f1']:.3f}   95% CI {ci['fraud_f1_ci95']} (P={p['fraud_precision']:.3f}, R={p['fraud_recall']:.3f})")
    print(f"Fraud ROC-AUC       : {p['fraud_roc_auc']:.3f}   95% CI {ci['fraud_roc_auc_ci95']} | PR-AUC={p['fraud_pr_auc']:.3f} {ci['fraud_pr_auc_ci95']}")
    print(f"OOD-25 Edge Suite   : Decision Acc={ood_metrics['decision_accuracy']*100:.1f}% | Route Acc={ood_metrics['route_accuracy']*100:.1f}% | Fraud F1={ood_metrics['fraud_f1']:.3f}")
    print(f"Citation Guard Test : {ablation_fault_guard['citation_regenerations']} injected faults (14.3%) -> {ablation_fault_guard['citation_valid_rate']*100:.2f}% final valid citations")
    print(f"ML Learned Weights  : {ml_scorer.weights}")
    print("=" * 88)
    return report


if __name__ == "__main__":
    run_full_evaluation()
