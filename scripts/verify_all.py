"""One-command 7-Gate Automated Verification Runner for VeriClaim (AXA HackShield E2).

Usage:
    python scripts/verify_all.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pymupdf as fitz

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _gate(name: str, fn: Any) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        detail = fn()
        return {
            "gate": name,
            "status": "PASS",
            "duration_s": round(time.perf_counter() - t0, 2),
            "detail": detail,
        }
    except Exception as exc:
        return {
            "gate": name,
            "status": "FAIL",
            "duration_s": round(time.perf_counter() - t0, 2),
            "detail": f"{type(exc).__name__}: {exc}",
        }


def _gate_official_cases() -> str:
    proc = subprocess.run(
        [sys.executable, "-m", "vericlaim", "demo"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    out = proc.stdout
    for cid in ("CLM-DEMO-001", "CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"):
        if cid not in out:
            raise AssertionError(f"Missing {cid} in demo output")
    if "FAIL" in out:
        raise AssertionError(f"Official demo reported FAIL:\n{out}")
    return "5/5 official cases PASS (CLM-DEMO-001 + CLM-SYN-001..004)"


def _gate_pytest() -> str:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    summary = (proc.stdout + "\n" + proc.stderr).strip().splitlines()[-1]
    if proc.returncode != 0:
        raise AssertionError(f"pytest failed:\n{proc.stdout}\n{proc.stderr}")
    return summary


def _gate_schema_contracts() -> str:
    import jsonschema

    schema = json.loads((REPO_ROOT / "contracts" / "evidence-store.schema.json").read_text(encoding="utf-8"))
    official_stores = sorted((REPO_ROOT / "results" / "official").glob("*-evidence-store.json"))
    if len(official_stores) < 5:
        raise AssertionError(f"Expected 5 official EvidenceStores, found {len(official_stores)}")
    for p in official_stores:
        jsonschema.validate(json.loads(p.read_text(encoding="utf-8")), schema)
    return f"{len(official_stores)}/{len(official_stores)} official EvidenceStores strictly match JSON Schema"


def _gate_eval_artifacts() -> str:
    metrics_path = REPO_ROOT / "results" / "eval" / "metrics.json"
    m = json.loads(metrics_path.read_text(encoding="utf-8"))
    p = m["hidden_test_primary"]
    assert p["scorer_mode"] == "noisy_or", f"Expected primary noisy_or, got {p['scorer_mode']}"
    assert p["citation_valid_rate"] == 1.0, "Citation validity must be 100%"
    assert p["schema_errors"] == 0, "Schema errors must be 0"
    plots = [
        "confusion_matrices.png",
        "fraud_pr_threshold_curve.png",
        "fraud_score_histogram.png",
        "vehide_results.png",
        "vehide_MaskPR_curve.png",
        "vehide_confusion_matrix_normalized.png",
    ]
    for pl in plots:
        if not (REPO_ROOT / "results" / "eval" / "plots" / pl).exists():
            raise AssertionError(f"Missing evaluation plot: {pl}")
    return (
        f"primary={p['scorer_mode']} acc={p['decision_accuracy']*100:.2f}% "
        f"fraud_f1={p['fraud_f1']:.3f} cit=100% ({len(plots)} plots verified)"
    )


def _gate_vehide_model() -> str:
    w = REPO_ROOT / "models" / "yolo26n_vehide_seg.pt"
    vm = json.loads((REPO_ROOT / "models" / "vehide_metrics.json").read_text(encoding="utf-8"))
    if not w.exists() or w.stat().st_size < 1_000_000:
        raise AssertionError("YOLO26n-seg weights missing or truncated")
    return (
        f"{w.name} ({w.stat().st_size / (1024*1024):.2f} MB) | "
        f"Box mAP@50={vm['box_mAP50']:.3f} | Mask mAP@50={vm['mask_mAP50']:.3f}"
    )


def _gate_pdf_report() -> str:
    pdf_path = REPO_ROOT / "report" / "VeriClaim_HackShield_E2_Report.pdf"
    doc = fitz.open(str(pdf_path))
    pages = len(doc)
    txt = "".join(p.get_text() for p in doc)
    doc.close()
    for bad in ("[TEAM_NAME", "[Member ", "member1@", "<your-username>", "BRANCH_VeriClaim_Squad"):
        if bad in txt:
            raise AssertionError(f"Placeholder '{bad}' still present in PDF report")
    for required in ("thing", "Nabil Baghoughi", "Mohamed Ouzerzou", "BRANCH_thing", "90.33%"):
        if required not in txt:
            raise AssertionError(f"Expected '{required}' missing in PDF report")
    return f"{pdf_path.name} ({pages} pages, {pdf_path.stat().st_size / 1024:.1f} KB, 0 placeholders)"


def _gate_git_security() -> str:
    for forbidden in (".env", "kaggle.json"):
        if (REPO_ROOT / forbidden).exists():
            raise AssertionError(f"Forbidden secret file exists in repo: {forbidden}")
    proc = subprocess.run(
        ["git", "ls-files"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    tracked = proc.stdout.splitlines()
    bad_imgs = [f for f in tracked if f.startswith("data/vehide/") and not f.endswith("README.md")]
    if bad_imgs:
        raise AssertionError(f"Raw VehiDE files tracked in Git: {bad_imgs[:5]}")
    return f"{len(tracked)} tracked files audited — 0 secrets, 0 raw VehiDE photos"


def main() -> int:
    gates = [
        ("1. Official Starter Cases (5/5)", _gate_official_cases),
        ("2. Full Automated Pytest Suite", _gate_pytest),
        ("3. EvidenceStore JSON Schema Contract", _gate_schema_contracts),
        ("4. Frozen Evaluation Metrics & Plots", _gate_eval_artifacts),
        ("5. VehiDE YOLO26n-seg Weights & Metrics", _gate_vehide_model),
        ("6. Technical PDF Report Integrity", _gate_pdf_report),
        ("7. Repository Security & Cleanliness", _gate_git_security),
    ]

    results = [_gate(name, fn) for name, fn in gates]
    passed = sum(1 for r in results if r["status"] == "PASS")

    print("=" * 94)
    print(f"VERICLAIM AUTOMATED VERIFICATION SCORECARD — {passed}/{len(results)} GATES PASSED")
    print("=" * 94)
    for r in results:
        icon = "[PASS]" if r["status"] == "PASS" else "[FAIL]"
        print(f"{icon} {r['gate']:<42} ({r['duration_s']:>5.2f}s) | {r['detail']}")
    print("=" * 94)

    out_path = REPO_ROOT / "results" / "verification_report.json"
    out_path.write_text(
        json.dumps({"passed": passed, "total": len(results), "gates": results}, indent=2) + "\n",
        encoding="utf-8",
    )
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
