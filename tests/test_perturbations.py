"""Perturbation & degraded-mode tests: real PDF, corrupted file, blurry image, duplicate pHash, LLM down."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pymupdf as fitz
from PIL import Image, ImageDraw, ImageFilter

from vericlaim.orchestrator import DEFAULT_SCHEMA_PATH, run_claim
from vericlaim.schemas import DecisionOutput, ErrorState, EvidenceStore


class FailingLLMExplainer:
    def generate_explanation(
        self,
        store: EvidenceStore,
        draft_decision: DecisionOutput,
    ) -> tuple[str, list[str]]:
        raise ConnectionError("Simulated LLM provider outage")


def _make_sharp_damage_png(path: Path) -> None:
    img = Image.new("RGB", (480, 320), color=(215, 222, 230))
    draw = ImageDraw.Draw(img)
    # High-contrast checkerboard vehicle silhouette + red damaged door region
    for x in range(40, 440, 20):
        draw.line([(x, 80), (x, 250)], fill=(40, 55, 70), width=2)
    for y in range(80, 250, 20):
        draw.line([(40, y), (440, y)], fill=(40, 55, 70), width=2)
    draw.rectangle([160, 110, 300, 220], fill=(225, 45, 45), outline=(90, 10, 10), width=4)
    img.save(path, format="PNG")


def _make_real_estimate_pdf(path: Path, amount: int = 2100, est_date: str = "2026-11-19") -> None:
    doc = fitz.open()
    page = doc.new_page()
    text = (
        "DEVIS DE REPARATION AUTOMOBILE\n"
        "Reference: DEV-PDF-901\n"
        "Zone: portiere avant gauche\n"
        f"Montant total TTC: {amount} EUR\n"
        f"Date du devis: {est_date}\n"
    )
    page.insert_text((50, 80), text, fontsize=12)
    doc.save(str(path))
    doc.close()


def test_real_pdf_and_sharp_raster_image_accepted_automatically(tmp_path: Path) -> None:
    img_path = tmp_path / "damage-left-side.png"
    pdf_path = tmp_path / "estimate.pdf"
    _make_sharp_damage_png(img_path)
    _make_real_estimate_pdf(pdf_path, amount=2100, est_date="2026-11-19")

    claim = {
        "claim_id": "CLM-PDF-001",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {
            "date": "2026-11-18",
            "type": "collision",
            "description": "Choc lateral sur la portiere avant gauche.",
        },
        "estimated_amount_eur": 2100,
        "attachments": [img_path.name, pdf_path.name],
    }
    res = run_claim(claim, base_dir=tmp_path)
    res.evidence_store.validate_json_contract(DEFAULT_SCHEMA_PATH)

    assert res.decision.decision == "covered"
    assert res.decision.route == "automatic"
    assert res.decision.eligible_amount_eur == 1800.0  # 2100 - 300 deductible
    assert "C-01" in res.decision.citations and "C-05" in res.decision.citations


def test_corrupted_fake_pdf_triggers_invalid_input_and_human_review(tmp_path: Path) -> None:
    img_path = tmp_path / "damage-left-side.png"
    bad_pdf = tmp_path / "corrupted.pdf"
    _make_sharp_damage_png(img_path)
    bad_pdf.write_bytes(b"NOT_A_VALID_PDF_HEADER_GARBAGE")

    claim = {
        "claim_id": "CLM-BAD-PDF",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {"date": "2026-11-18", "type": "collision", "description": "Choc lateral gauche."},
        "estimated_amount_eur": 1800,
        "attachments": [img_path.name, bad_pdf.name],
    }
    res = run_claim(claim, base_dir=tmp_path)
    assert ErrorState.INVALID_INPUT in res.decision.error_states
    assert res.decision.route == "human_review"
    assert res.decision.decision == "undetermined"
    assert "C-03" in res.decision.citations


def test_blurry_low_quality_image_routes_to_human_review(tmp_path: Path) -> None:
    blurry_path = tmp_path / "blurry-left-side.png"
    pdf_path = tmp_path / "estimate.pdf"
    arr = np.full((300, 400, 3), 128, dtype=np.uint8)
    blurry_img = Image.fromarray(arr).filter(ImageFilter.GaussianBlur(radius=12))
    blurry_img.save(blurry_path)
    _make_real_estimate_pdf(pdf_path)

    claim = {
        "claim_id": "CLM-BLUR-001",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {"date": "2026-11-18", "type": "collision", "description": "Choc lateral gauche."},
        "estimated_amount_eur": 2100,
        "attachments": [blurry_path.name, pdf_path.name],
    }
    res = run_claim(claim, base_dir=tmp_path)
    assert ErrorState.LOW_QUALITY in res.decision.error_states
    assert res.decision.route == "human_review"
    assert "C-03" in res.decision.citations


def test_duplicate_image_phash_across_two_claims_triggers_fraud_review(tmp_path: Path) -> None:
    img_path = tmp_path / "damage-left-side.png"
    pdf_path = tmp_path / "estimate.pdf"
    _make_sharp_damage_png(img_path)
    _make_real_estimate_pdf(pdf_path, amount=2100, est_date="2026-11-19")

    phash_db: dict[str, str] = {}
    claim_a = {
        "claim_id": "CLM-DUP-A",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {"date": "2026-11-18", "type": "collision", "description": "Choc lateral gauche."},
        "estimated_amount_eur": 2100,
        "attachments": [img_path.name, pdf_path.name],
    }
    claim_b = {**claim_a, "claim_id": "CLM-DUP-B"}

    res_a = run_claim(claim_a, base_dir=tmp_path, known_phashes=phash_db)
    res_b = run_claim(claim_b, base_dir=tmp_path, known_phashes=phash_db)

    assert res_a.decision.decision == "covered"
    assert res_b.decision.route == "fraud_review"
    assert res_b.decision.fraud_risk == "high"
    assert "C-04" in res_b.decision.citations


def test_llm_unavailable_degrades_gracefully_to_deterministic_decision(tmp_path: Path) -> None:
    img_path = tmp_path / "damage-left-side.png"
    pdf_path = tmp_path / "estimate.pdf"
    _make_sharp_damage_png(img_path)
    _make_real_estimate_pdf(pdf_path, amount=2100, est_date="2026-11-19")

    claim = {
        "claim_id": "CLM-LLM-DOWN",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {"date": "2026-11-18", "type": "collision", "description": "Choc lateral gauche."},
        "estimated_amount_eur": 2100,
        "attachments": [img_path.name, pdf_path.name],
    }
    res = run_claim(claim, base_dir=tmp_path, explainer=FailingLLMExplainer())
    assert ErrorState.MODEL_UNAVAILABLE in res.decision.error_states
    assert res.decision.decision == "covered"
    assert res.decision.eligible_amount_eur == 1800.0
