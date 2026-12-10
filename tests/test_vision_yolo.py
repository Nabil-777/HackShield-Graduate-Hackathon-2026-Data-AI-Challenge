"""Automated verification of the fine-tuned VehiDE YOLO26n-seg vision backend and explicit fallback."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pymupdf as fitz
from PIL import Image

from vericlaim.agents.image_agent import run_image_agent
from vericlaim.orchestrator import (
    DEFAULT_SCHEMA_PATH,
    DEFAULT_VEHICLE_GATE_WEIGHTS,
    DEFAULT_YOLO_WEIGHTS,
    run_claim,
)
from vericlaim.schemas import AttachmentKind, CanonicalAttachment, EvidenceStore


def _make_textured_test_jpeg(path: Path, seed: int = 42) -> Path:
    """Create a synthetic textured RGB JPEG (no external dataset image stored in Git)."""
    rng = np.random.default_rng(seed)
    base = np.full((320, 480, 3), 128, dtype=np.int16)
    # Add structured high-contrast edges so Laplacian variance comfortably passes the blur gate
    for y in range(40, 280, 24):
        base[y : y + 4, 40:440] = 215
    for x in range(60, 420, 32):
        base[40:280, x : x + 3] = 55
    noise = rng.integers(-18, 19, size=base.shape, dtype=np.int16)
    arr = np.clip(base + noise, 0, 255).astype(np.uint8)
    Image.fromarray(arr, mode="RGB").save(path, format="JPEG", quality=92)
    return path


def test_yolo_weights_load_and_execute_inference(tmp_path: Path) -> None:
    assert DEFAULT_YOLO_WEIGHTS.exists(), f"Expected trained weights at {DEFAULT_YOLO_WEIGHTS}"
    img_path = _make_textured_test_jpeg(tmp_path / "front_bumper_photo.jpg")
    att = CanonicalAttachment(
        raw_path=img_path.name,
        resolved_path=str(img_path),
        declared_kind=AttachmentKind.IMAGE,
        exists=True,
        size_bytes=img_path.stat().st_size,
    )

    evs, errs = run_image_agent(
        "CLM-YOLO-UNIT-001",
        [att],
        known_phashes={},
        yolo_weights_path=DEFAULT_YOLO_WEIGHTS,
        vision_backend="yolo",
    )
    assert errs == []
    assert len(evs) == 1
    attrs = evs[0].attributes
    assert attrs["extraction_mode"] == "yolo_seg_vehide"
    assert "vision_fallback_reason" not in attrs
    assert isinstance(attrs["damage_classes"], list)
    assert attrs["usable"] is True

    store = EvidenceStore(claim_id="CLM-YOLO-UNIT-001", domain="auto", evidences=evs)
    store.validate_json_contract(DEFAULT_SCHEMA_PATH)


def test_yolo_missing_weights_falls_back_explicitly_never_silently(tmp_path: Path) -> None:
    img_path = _make_textured_test_jpeg(tmp_path / "rear_door_photo.jpg", seed=7)
    att = CanonicalAttachment(
        raw_path=img_path.name,
        resolved_path=str(img_path),
        declared_kind=AttachmentKind.IMAGE,
        exists=True,
        size_bytes=img_path.stat().st_size,
    )

    evs, errs = run_image_agent(
        "CLM-YOLO-FALLBACK-001",
        [att],
        known_phashes={},
        yolo_weights_path=tmp_path / "nonexistent_weights.pt",
        vision_backend="yolo",
    )
    assert errs == []
    assert len(evs) == 1
    attrs = evs[0].attributes
    assert attrs["extraction_mode"] == "raster_heuristic"
    assert attrs["vision_fallback_reason"] == "weights_missing"


def test_full_pipeline_with_yolo_backend_validates_contract(tmp_path: Path) -> None:
    img_path = _make_textured_test_jpeg(tmp_path / "left_door_photo.jpg", seed=99)
    pdf_path = tmp_path / "repair_estimate.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (50, 80),
        "DEVIS DE REPARATION\nDate : 2026-11-18\nZone : portiere gauche (left door)\nTotal TTC : 1850 EUR",
    )
    doc.save(str(pdf_path))
    doc.close()

    claim = {
        "claim_id": "CLM-YOLO-E2E-001",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {
            "date": "2026-11-17",
            "type": "collision",
            "description": "Lateral impact on left door while parking.",
        },
        "estimated_amount_eur": 1850,
        "attachments": [img_path.name, pdf_path.name],
    }
    res = run_claim(claim, base_dir=tmp_path, vision_backend="yolo", vehicle_gate_weights_path=None)
    img_ev = next(e for e in res.evidence_store.evidences if e.source_type == "image")
    assert img_ev.attributes["extraction_mode"] == "yolo_seg_vehide"

    valid_ids = {e.evidence_id for e in res.evidence_store.evidences} | {
        str(e.attributes["clause_id"])
        for e in res.evidence_store.evidences
        if e.source_type == "contract" and "clause_id" in e.attributes
    }
    assert set(res.decision.citations) <= valid_ids


def test_stage1_vehicle_gate_rejects_non_vehicle_image(tmp_path: Path) -> None:
    """Off-topic / non-vehicle image must be blocked by Stage-1 COCO gate -> human_review (C-03), 0 EUR."""
    assert DEFAULT_VEHICLE_GATE_WEIGHTS.exists(), f"Missing Stage-1 gate weights: {DEFAULT_VEHICLE_GATE_WEIGHTS}"
    img_path = _make_textured_test_jpeg(tmp_path / "offtopic_non_car.jpg", seed=314)
    pdf_path = tmp_path / "devis_valide.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (50, 80),
        "DEVIS DE REPARATION\nDate : 2026-11-18\nZone : pare-chocs avant\nTotal TTC : 2400 EUR",
    )
    doc.save(str(pdf_path))
    doc.close()

    claim = {
        "claim_id": "CLM-GATE-NONCAR-001",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {
            "date": "2026-11-17",
            "type": "collision",
            "description": "Choc frontal sur le pare-chocs avant.",
        },
        "estimated_amount_eur": 2400,
        "attachments": [img_path.name, pdf_path.name],
    }
    res = run_claim(
        claim,
        base_dir=tmp_path,
        vision_backend="yolo",
        vehicle_gate_weights_path=DEFAULT_VEHICLE_GATE_WEIGHTS,
    )
    img_ev = next(e for e in res.evidence_store.evidences if e.source_type == "image")
    assert img_ev.attributes["extraction_mode"] == "yolo_vehicle_gate"
    assert img_ev.attributes["vehicle_detected"] is False
    assert img_ev.attributes["quality_status"] == "no_vehicle_detected"
    assert img_ev.attributes["usable"] is False
    assert res.decision.decision == "undetermined"
    assert res.decision.route == "human_review"
    assert res.decision.eligible_amount_eur == 0.0
    assert "C-03" in res.decision.clause_citations
    res.evidence_store.validate_json_contract(DEFAULT_SCHEMA_PATH)
