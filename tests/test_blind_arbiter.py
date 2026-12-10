"""Proof that BlindArbiter never reads raw files: identical output after raw files are deleted."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from vericlaim.arbiter import arbitrate
from vericlaim.orchestrator import REPO_ROOT, run_claim


def test_blind_arbiter_runs_with_all_raw_attachments_deleted(tmp_path: Path) -> None:
    # Copy sample-claim into an isolated temp workspace
    src_dir = REPO_ROOT / "data" / "sample-claim"
    work_dir = tmp_path / "sample-claim"
    shutil.copytree(src_dir, work_dir)

    raw_claim = json.loads((work_dir / "claim.json").read_text(encoding="utf-8"))
    full_result = run_claim(raw_claim, base_dir=work_dir)
    serialized_store = full_result.evidence_store.model_copy(deep=True)

    # Delete the entire raw directory (images, repair-estimate.txt, claim.json)
    shutil.rmtree(work_dir)
    assert not work_dir.exists()

    # Re-run the Blind Arbiter using ONLY the EvidenceStore
    blind_decision, precond_met, regens = arbitrate(
        serialized_store,
        fraud_risk=full_result.decision.fraud_risk,
    )

    assert precond_met is True
    assert regens == 0
    assert blind_decision.decision == full_result.decision.decision == "covered"
    assert blind_decision.route == full_result.decision.route == "automatic"
    assert blind_decision.eligible_amount_eur == full_result.decision.eligible_amount_eur == 1550.0
    assert blind_decision.citations == full_result.decision.citations
