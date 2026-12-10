"""Independent Dual-Annotator Human Evaluation & Cohen's Kappa Runner for VeriClaim.

Usage:
    # Step 1 (blind annotation — 3 min each):
    python scripts/eval_human_cases.py --annotate nabil
    python scripts/eval_human_cases.py --annotate mohamed

    # Step 2 (compute inter-annotator Cohen's kappa + VeriClaim vs human consensus):
    python scripts/eval_human_cases.py --evaluate

    # Dry-run pipeline check without human labels:
    python scripts/eval_human_cases.py --check-template
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf as fitz
from PIL import Image, ImageFilter
from sklearn.metrics import accuracy_score, cohen_kappa_score

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

os.environ.setdefault("VERICLAIM_VISION", "heuristic")

from vericlaim.orchestrator import run_claim

CASES_PATH = REPO_ROOT / "data" / "human_eval" / "human_cases.json"
REPORT_OUT = REPO_ROOT / "results" / "eval" / "human_eval_report.json"

DECISION_CHOICES = {"1": "covered", "2": "not_covered", "3": "undetermined"}
ROUTE_CHOICES = {"1": "automatic", "2": "human_review", "3": "fraud_review"}


def _build_temp_assets(spec: dict[str, Any], tmp_dir: Path) -> list[str]:
    att_names: list[str] = []
    photo_spec = spec.get("photo")
    if photo_spec:
        fname = photo_spec["filename"]
        path = tmp_dir / fname
        rng = np.random.default_rng(77)
        arr = np.full((320, 480, 3), 135, dtype=np.int16)
        for y in range(30, 290, 24):
            arr[y : y + 3, 30:450] = 205
        for x in range(40, 440, 28):
            arr[30:290, x : x + 2] = 65
        arr = np.clip(arr + rng.integers(-10, 11, size=arr.shape), 0, 255).astype(np.uint8)
        if photo_spec.get("has_damage"):
            arr[110:190, 140:280] = [215, 45, 45]
        img = Image.fromarray(arr, mode="RGB")
        if photo_spec.get("blur"):
            img = img.filter(ImageFilter.GaussianBlur(radius=9))
        exif_date = photo_spec.get("exif_date")
        if exif_date:
            exif = img.getexif()
            exif[36867] = f"{exif_date.replace('-', ':')} 10:15:00"
            img.save(path, format="JPEG", quality=92, exif=exif.tobytes())
        else:
            img.save(path, format="JPEG", quality=92)
        att_names.append(fname)

    pdf_spec = spec.get("estimate_pdf")
    if pdf_spec:
        pdf_name = "devis_garage.pdf"
        pdf_path = tmp_dir / pdf_name
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text(
            (50, 72),
            f"GARAGE ATLAS\n"
            f"Date du devis : {pdf_spec['date']}\n"
            f"Zone : {pdf_spec['zone']}\n"
            f"Montant total TTC : {pdf_spec['amount_eur']} EUR",
            fontsize=11,
        )
        doc.save(str(pdf_path))
        doc.close()
        att_names.append(pdf_name)
    return att_names


def _run_case(case: dict[str, Any]) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as td:
        tmp_dir = Path(td)
        att_names = _build_temp_assets(case["attachments_spec"], tmp_dir)
        claim = dict(case["claim"])
        claim["attachments"] = att_names
        res = run_claim(claim, base_dir=tmp_dir)
        return {
            "decision": res.decision.decision,
            "route": res.decision.route,
            "fraud_score": res.decision.fraud_score,
            "eligible_amount_eur": res.decision.eligible_amount_eur,
            "clauses": res.decision.clause_citations,
        }


def annotate_interactive(annotator: str) -> None:
    data = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    print(f"\n=== ANNOTATION AVEUGLE — ANNOTATEUR : {annotator.upper()} ===")
    print("Aucun resultat de VeriClaim ni de votre coequipier n'est affiche.\n")
    for idx, case in enumerate(data["cases"], start=1):
        print("-" * 78)
        print(f"[{idx}/{len(data['cases'])}] {case['case_id']}")
        print(case["narrative_for_human"])
        cur = case["annotations"].setdefault(annotator, {"decision": None, "route": None, "note": ""})
        while True:
            d_in = input("  Decision [1=covered, 2=not_covered, 3=undetermined]: ").strip()
            if d_in in DECISION_CHOICES:
                cur["decision"] = DECISION_CHOICES[d_in]
                break
        while True:
            r_in = input("  Route    [1=automatic, 2=human_review, 3=fraud_review]: ").strip()
            if r_in in ROUTE_CHOICES:
                cur["route"] = ROUTE_CHOICES[r_in]
                break
        cur["note"] = input("  Note courte (optionnel): ").strip()
    CASES_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nAnnotations de '{annotator}' enregistrees dans {CASES_PATH}.")


def evaluate_human_cases(check_only: bool = False) -> dict[str, Any]:
    data = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    cases = data["cases"]
    preds = {c["case_id"]: _run_case(c) for c in cases}

    if check_only:
        print(f"Template OK: {len(cases)} human cases execute cleanly through VeriClaim (no labels required yet).")
        return {"n_cases": len(cases), "status": "template_ready"}

    n_decs, m_decs, n_routes, m_routes = [], [], [], []
    consensus_dec_true, consensus_dec_pred = [], []
    consensus_route_true, consensus_route_pred = [], []
    per_case: list[dict[str, Any]] = []

    for c in cases:
        ann = c["annotations"]
        n_a = ann.get("nabil", {})
        m_a = ann.get("mohamed", {})
        if not (n_a.get("decision") and m_a.get("decision") and n_a.get("route") and m_a.get("route")):
            raise SystemExit(
                f"Missing human annotations on {c['case_id']}. "
                "Both Nabil and Mohamed must run `--annotate nabil` and `--annotate mohamed` first."
            )
        p = preds[c["case_id"]]
        n_decs.append(n_a["decision"])
        m_decs.append(m_a["decision"])
        n_routes.append(n_a["route"])
        m_routes.append(m_a["route"])

        dec_agree = n_a["decision"] == m_a["decision"]
        route_agree = n_a["route"] == m_a["route"]
        if dec_agree:
            consensus_dec_true.append(n_a["decision"])
            consensus_dec_pred.append(p["decision"])
        if route_agree:
            consensus_route_true.append(n_a["route"])
            consensus_route_pred.append(p["route"])
        per_case.append(
            {
                "case_id": c["case_id"],
                "nabil": n_a,
                "mohamed": m_a,
                "humans_agree_decision": dec_agree,
                "humans_agree_route": route_agree,
                "vericlaim": p,
            }
        )

    kappa_dec = float(cohen_kappa_score(n_decs, m_decs))
    kappa_route = float(cohen_kappa_score(n_routes, m_routes))
    report = {
        "n_cases": len(cases),
        "inter_annotator": {
            "raw_agreement_decision": round(sum(a == b for a, b in zip(n_decs, m_decs)) / len(cases), 4),
            "cohen_kappa_decision": round(kappa_dec, 4),
            "raw_agreement_route": round(sum(a == b for a, b in zip(n_routes, m_routes)) / len(cases), 4),
            "cohen_kappa_route": round(kappa_route, 4),
        },
        "vericlaim_vs_human_consensus": {
            "n_consensus_decision": len(consensus_dec_true),
            "decision_accuracy": round(float(accuracy_score(consensus_dec_true, consensus_dec_pred)), 4)
            if consensus_dec_true
            else None,
            "n_consensus_route": len(consensus_route_true),
            "route_accuracy": round(float(accuracy_score(consensus_route_true, consensus_route_pred)), 4)
            if consensus_route_true
            else None,
        },
        "vericlaim_vs_nabil_decision_acc": round(
            float(accuracy_score(n_decs, [preds[c["case_id"]]["decision"] for c in cases])), 4
        ),
        "vericlaim_vs_mohamed_decision_acc": round(
            float(accuracy_score(m_decs, [preds[c["case_id"]]["decision"] for c in cases])), 4
        ),
        "cases": per_case,
    }
    REPORT_OUT.parent.mkdir(parents=True, exist_ok=True)
    REPORT_OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "cases"}, indent=2))
    print(f"\nSaved human evaluation report to {REPORT_OUT}")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="VeriClaim Dual-Annotator Blind Human Evaluation")
    parser.add_argument("--annotate", choices=["nabil", "mohamed"], help="Run blind CLI annotation for a teammate")
    parser.add_argument("--evaluate", action="store_true", help="Compute Cohen's kappa and VeriClaim accuracy")
    parser.add_argument("--check-template", action="store_true", help="Verify template executes cleanly")
    args = parser.parse_args()

    if args.annotate:
        annotate_interactive(args.annotate)
    elif args.check_template:
        evaluate_human_cases(check_only=True)
    elif args.evaluate:
        evaluate_human_cases(check_only=False)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
