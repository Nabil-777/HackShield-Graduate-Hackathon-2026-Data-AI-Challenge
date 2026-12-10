"""Measure the pipeline's response to unavailable inputs and components."""

from __future__ import annotations

import json
import os
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

import pymupdf

from vericlaim import orchestrator
from vericlaim.rag.citation_validator import validate_citations

STARTER_DIR = orchestrator.REPO_ROOT / "data" / "synthetic-dataset"
SCENARIOS = (
    "baseline",
    "no_image",
    "no_document",
    "image_agent_crash",
    "document_agent_crash",
    "yolo_weights_missing",
)


def _crash(*args: Any, **kwargs: Any) -> None:
    raise RuntimeError("Injected agent failure")


def _rasterize_svg(source: Path, scratch: Path) -> str:
    # Starter SVGs bypass YOLO, so exercise the raster path with the same artwork.
    raster = scratch / source.with_suffix(".png").name
    if not raster.exists():
        with pymupdf.open(source) as svg:
            svg[0].get_pixmap().save(raster)
    return str(raster)


def run_unavailability_scenarios() -> dict[str, Any]:
    """Run each fault against the four starter claims and report per-claim outcomes."""
    claims = json.loads((STARTER_DIR / "claims.json").read_text(encoding="utf-8"))
    crash_agents = {
        "image_agent_crash": "run_image_agent",
        "document_agent_crash": "run_document_agent",
    }
    report = {}
    with TemporaryDirectory() as scratch_dir, patch.dict(os.environ, VERICLAIM_VISION="heuristic"):
        scratch = Path(scratch_dir)
        for scenario in SCENARIOS:
            agent = crash_agents.get(scenario)
            fault = patch.object(orchestrator, agent, _crash) if agent else nullcontext()
            cases = []
            with fault:
                for raw_claim in claims:
                    claim = dict(raw_claim)
                    options = {}
                    if scenario == "no_image":
                        claim["attachments"] = [
                            path for path in claim["attachments"] if not path.endswith(".svg")
                        ]
                    elif scenario == "no_document":
                        claim["attachments"] = [
                            path for path in claim["attachments"] if not path.endswith("repair-estimate.txt")
                        ]
                    elif scenario == "yolo_weights_missing":
                        claim["attachments"] = [
                            _rasterize_svg(STARTER_DIR / path, scratch) if path.endswith(".svg") else path
                            for path in claim["attachments"]
                        ]
                        options = {
                            "vision_backend": "yolo",
                            "yolo_weights_path": scratch / "missing.pt",
                            "vehicle_gate_weights_path": None,
                        }

                    result = orchestrator.run_claim(claim, base_dir=STARTER_DIR, **options)
                    decision = result.decision
                    citations = validate_citations(
                        result.evidence_store, decision.citations, decision.decision, decision.route
                    )
                    cases.append({
                        "claim_id": decision.claim_id,
                        "decision": decision.decision,
                        "route": decision.route,
                        "error_states": [error.value for error in decision.error_states],
                        "citations_valid": citations.referential_valid,
                        "failed_steps": [step.step_name for step in result.trace if step.status == "error"],
                        "vision_fallback_reasons": sorted({
                            evidence.attributes["vision_fallback_reason"]
                            for evidence in result.evidence_store.evidences
                            if "vision_fallback_reason" in evidence.attributes
                        }),
                    })

            review_count = sum(case["route"] in {"human_review", "fraud_review"} for case in cases)
            report[scenario] = {
                "n_claims": len(cases),
                "review_count": review_count,
                "review_percentage": 100 * review_count / len(cases),
                "cases": cases,
            }
    return report
