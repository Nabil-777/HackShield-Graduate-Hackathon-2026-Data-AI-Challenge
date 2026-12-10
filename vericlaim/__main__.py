"""Cross-platform CLI entrypoint: python -m vericlaim demo | run <claim.json> | eval."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from vericlaim.llm import LiteLLMExplainer
from vericlaim.orchestrator import REPO_ROOT, run_claim
from vericlaim.writer import save_pipeline_outputs


def _cmd_demo(use_llm: bool) -> int:
    explainer = LiteLLMExplainer() if use_llm else None
    if use_llm and explainer and not explainer.is_configured:
        print("[info] LLM_API_KEY non configure -> execution en mode deterministe/hybride local.")
        explainer = None

    out_dir = REPO_ROOT / "results" / "official"
    sample_path = REPO_ROOT / "data" / "sample-claim" / "claim.json"
    syn_claims_path = REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"
    expected_path = REPO_ROOT / "data" / "synthetic-dataset" / "expected-results.json"

    cases: list[tuple[str, dict, Path]] = []
    if sample_path.exists():
        cases.append(("sample-claim/claim.json", json.loads(sample_path.read_text(encoding="utf-8")), sample_path.parent))
    if syn_claims_path.exists():
        for item in json.loads(syn_claims_path.read_text(encoding="utf-8")):
            cases.append(("synthetic-dataset/claims.json", item, syn_claims_path.parent))

    expected_map = {
        rec["claim_id"]: rec
        for rec in json.loads(expected_path.read_text(encoding="utf-8"))
    } if expected_path.exists() else {}

    print("=" * 92)
    print(f"{'CLAIM ID':<15} {'DECISION':<14} {'ROUTE':<14} {'FRAUD':<14} {'ELIGIBLE':<11} {'LATENCY':<10} {'STATUS'}")
    print("=" * 92)

    all_passed = True
    for src_name, raw_claim, base_dir in cases:
        res = run_claim(raw_claim, base_dir=base_dir, explainer=explainer, source_name=src_name)
        paths = save_pipeline_outputs(res, out_dir)

        if res.decision.claim_id == "CLM-SYN-001":
            example_target = REPO_ROOT / "results" / "example-decision.json"
            example_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(paths["decision"], example_target)

        exp = expected_map.get(res.decision.claim_id)
        status = "DEMO-OK"
        if exp:
            ok_dec = res.decision.coverage_decision == exp["coverage_decision"]
            ok_route = res.decision.route == exp["route"]
            ok_fraud = res.decision.fraud_risk == exp["fraud_risk"]
            ok_cit = all(req in res.decision.citations for req in exp["required_citations"])
            if ok_dec and ok_route and ok_fraud and ok_cit:
                status = "PASS"
            else:
                status = "MISMATCH"
                all_passed = False

        fraud_str = f"{res.decision.fraud_risk} ({res.decision.fraud_score:.2f})"
        amt_str = f"{res.decision.eligible_amount_eur:.0f} EUR"
        lat_str = f"{res.total_duration_ms:.1f} ms"
        print(
            f"{res.decision.claim_id:<15} {res.decision.decision:<14} {res.decision.route:<14} "
            f"{fraud_str:<14} {amt_str:<11} {lat_str:<10} {status}"
        )
        print(f"   citations: {res.decision.citations}")

    print("=" * 92)
    print(f"Sorties enregistrees dans : {out_dir}")
    return 0 if all_passed else 1


def _cmd_run(claim_file: Path, out_dir: Path, use_llm: bool) -> int:
    raw = json.loads(claim_file.read_text(encoding="utf-8"))
    explainer = LiteLLMExplainer() if use_llm else None
    if explainer and not explainer.is_configured:
        explainer = None
    items = raw if isinstance(raw, list) else [raw]
    for item in items:
        res = run_claim(item, base_dir=claim_file.parent, explainer=explainer, source_name=claim_file.name)
        paths = save_pipeline_outputs(res, out_dir)
        print(json.dumps(json.loads(paths["decision"].read_text(encoding="utf-8")), indent=2, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vericlaim", description="VeriClaim Multimodal Auto Claim Arbitrator")
    sub = parser.add_subparsers(dest="command", required=True)

    p_demo = sub.add_parser("demo", help="Execute VeriClaim sur sample-claim et les 4 cas synthetic-dataset")
    p_demo.add_argument("--llm", action="store_true", help="Activer LiteLLM si configure dans .env")

    p_run = sub.add_parser("run", help="Traiter un fichier JSON de sinistre")
    p_run.add_argument("claim_file", type=Path)
    p_run.add_argument("--out", type=Path, default=REPO_ROOT / "results" / "custom")
    p_run.add_argument("--llm", action="store_true")

    sub.add_parser("eval", help="Executer le banc d'evaluation complet (VeriClaim-230 + ablations)")

    args = parser.parse_args(argv)
    if args.command == "demo":
        return _cmd_demo(use_llm=args.llm)
    if args.command == "run":
        return _cmd_run(args.claim_file, args.out, use_llm=args.llm)
    if args.command == "eval":
        from scripts.run_eval import run_full_evaluation

        run_full_evaluation()
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
