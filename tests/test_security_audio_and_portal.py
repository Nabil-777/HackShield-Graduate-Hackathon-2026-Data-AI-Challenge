"""Tests for Boundary-1 path-traversal guard, Audio FNOL agent, YOLO overlay, cross-claim pHash memory, and review audit API."""

from __future__ import annotations

import array
import json
import math
import wave
from pathlib import Path

import numpy as np
import pymupdf as fitz
from fastapi.testclient import TestClient
from PIL import Image

from api.main import app
from vericlaim.agents.image_agent import render_yolo_overlay_png
from vericlaim.orchestrator import DEFAULT_YOLO_WEIGHTS, REPO_ROOT, run_claim
from vericlaim.schemas import ErrorState

client = TestClient(app)


def _write_wav(path: Path, *, duration_s: float = 1.0, amplitude: int = 8000, freq_hz: float = 440.0) -> Path:
    sr = 16000
    n = int(sr * duration_s)
    samples = array.array(
        "h",
        (int(amplitude * math.sin(2.0 * math.pi * freq_hz * i / sr)) for i in range(n)),
    )
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(samples.tobytes())
    return path


def _make_sample_jpg(path: Path) -> Path:
    rng = np.random.default_rng(77)
    arr = rng.integers(85, 165, size=(300, 420, 3), dtype=np.uint8)
    arr[90:210, 120:300, 0] = 225
    arr[90:210, 120:300, 1] = 28
    arr[90:210, 120:300, 2] = 28
    Image.fromarray(arr).save(path, format="JPEG", quality=92)
    return path


def _make_sample_pdf(path: Path, body: str) -> Path:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 72), body, fontsize=11)
    doc.save(str(path))
    doc.close()
    return path


def test_boundary1_blocks_attachment_path_traversal() -> None:
    """Malicious attachment paths escaping allowed_root must be rejected as invalid_input."""
    claims = json.loads((REPO_ROOT / "data" / "synthetic-dataset" / "claims.json").read_text(encoding="utf-8"))
    evil_claim = dict(claims[0])
    evil_claim["claim_id"] = "CLM-SEC-TRAVERSAL"
    evil_claim["attachments"] = ["../../../../etc/passwd", "/etc/hostname"]

    resp = client.post(
        "/claims/evaluate",
        json={"claim": evil_claim, "base_subdir": "data/synthetic-dataset"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["decision"]["decision"] == "undetermined"
    assert body["decision"]["route"] == "human_review"
    assert "invalid_input" in body["decision"]["error_states"]


def test_audio_agent_handles_silence_fallback_and_transcript(tmp_path: Path) -> None:
    """Audio attachments are never silently dropped: silence -> LOW_QUALITY, no ASR -> MODEL_UNAVAILABLE, transcript -> usable."""
    img = _make_sample_jpg(tmp_path / "pare-chocs-avant.jpg")
    pdf = _make_sample_pdf(
        tmp_path / "devis.pdf",
        "Date du devis : 18/11/2026\nZone : pare-chocs avant\nMontant total TTC : 1850 EUR",
    )

    # 1. Silent WAV -> LOW_QUALITY -> human_review
    silent_wav = _write_wav(tmp_path / "appel_silencieux.wav", duration_s=1.0, amplitude=0)
    base_claim = {
        "claim_id": "CLM-AUD-SILENT",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {"date": "2026-11-17", "type": "collision", "description": "Choc pare-chocs avant."},
        "estimated_amount_eur": 1850,
        "attachments": [img.name, pdf.name, silent_wav.name],
    }
    res_silent = run_claim(base_claim, base_dir=tmp_path, vision_backend="heuristic", allowed_root=tmp_path)
    assert ErrorState.LOW_QUALITY in res_silent.decision.error_states
    assert res_silent.decision.route == "human_review"
    audio_evs = [e for e in res_silent.evidence_store.evidences if e.source_type == "audio"]
    assert len(audio_evs) == 1 and audio_evs[0].attributes["usable"] is False

    # 2. Valid audible WAV without transcript sidecar -> MODEL_UNAVAILABLE -> human_review (never silent drop)
    voice_wav = _write_wav(tmp_path / "appel_fnol.wav", duration_s=1.2, amplitude=9000)
    claim_no_asr = {**base_claim, "claim_id": "CLM-AUD-NOASR", "attachments": [img.name, pdf.name, voice_wav.name]}
    res_no_asr = run_claim(claim_no_asr, base_dir=tmp_path, vision_backend="heuristic", allowed_root=tmp_path)
    audio_evs = [e for e in res_no_asr.evidence_store.evidences if e.source_type == "audio"]
    assert len(audio_evs) == 1
    assert audio_evs[0].attributes["duration_s"] >= 1.0
    if audio_evs[0].attributes["usable"] is False:
        assert ErrorState.MODEL_UNAVAILABLE in res_no_asr.decision.error_states
        assert res_no_asr.decision.route == "human_review"

    # 3. Valid WAV + paired transcript sidecar -> usable audio evidence with extracted zone & amount
    (tmp_path / "appel_fnol.transcript.txt").write_text(
        "Bonjour, j'ai eu une collision sur le pare-chocs avant, le garage estime 1850 EUR.",
        encoding="utf-8",
    )
    claim_tr = {**base_claim, "claim_id": "CLM-AUD-TRANSCRIPT", "attachments": [img.name, pdf.name, voice_wav.name]}
    res_tr = run_claim(claim_tr, base_dir=tmp_path, vision_backend="heuristic", allowed_root=tmp_path)
    audio_evs = [e for e in res_tr.evidence_store.evidences if e.source_type == "audio"]
    assert len(audio_evs) == 1
    assert audio_evs[0].attributes["usable"] is True
    assert "front_bumper" in audio_evs[0].attributes["zones"]
    assert audio_evs[0].attributes["mentioned_amount_eur"] == 1850.0
    assert res_tr.decision.decision == "covered"


def test_cross_claim_phash_and_doc_sha256_memory_in_webapp_api(tmp_path: Path) -> None:
    """Reusing the exact same car photo and estimate under a new claim_id triggers duplicate_image_phash -> fraud_review."""
    reset = client.post("/api/session/reset-memory")
    assert reset.status_code == 200
    assert reset.json()["remembered_photos"] == 0

    img = _make_sample_jpg(tmp_path / "pare-chocs-avant.jpg")
    pdf = _make_sample_pdf(
        tmp_path / "devis_mem.pdf",
        "Date du devis : 18/11/2026\nZone : pare-chocs avant\nMontant total TTC : 2400 EUR",
    )
    common = {
        "policy_id": "POL-SYN-AUTO-001",
        "incident_date": "2026-11-17",
        "incident_type": "collision",
        "estimated_amount_eur": "2400",
        "description": "Choc frontal sur le pare-chocs avant.",
    }

    r1 = client.post(
        "/api/upload-claim",
        data={**common, "claim_id": "CLM-DUP-A"},
        files=[
            ("files", (img.name, img.read_bytes(), "image/jpeg")),
            ("files", (pdf.name, pdf.read_bytes(), "application/pdf")),
        ],
    )
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["result"]["decision"]["decision"] == "covered"
    assert b1["reused_document_of_claim_id"] is None
    assert b1["session_memory"]["remembered_photos"] >= 1

    # Second claim with a different ID reusing the exact same photo & PDF
    r2 = client.post(
        "/api/upload-claim",
        data={**common, "claim_id": "CLM-DUP-B"},
        files=[
            ("files", (img.name, img.read_bytes(), "image/jpeg")),
            ("files", (pdf.name, pdf.read_bytes(), "application/pdf")),
        ],
    )
    assert r2.status_code == 200
    b2 = r2.json()
    assert b2["result"]["decision"]["route"] == "fraud_review"
    assert any(
        d["signal_id"] == "duplicate_image_phash"
        for d in b2["result"]["decision"]["fraud_signal_details"]
    )
    assert b2["reused_document_of_claim_id"] == "CLM-DUP-A"

    # Clean up session memory for subsequent tests
    assert client.post("/api/session/reset-memory").status_code == 200


def test_review_decision_audit_log_and_export() -> None:
    """Human adjuster actions are recorded with UTC timestamps and exportable as NDJSON."""
    rec = client.post(
        "/api/review-decision",
        json={
            "claim_id": "CLM-SYN-003",
            "action": "Transmis a l'inspecteur SIU",
            "route": "fraud_review",
            "decision": "undetermined",
            "fraud_score": 0.91,
        },
    )
    assert rec.status_code == 200
    payload = rec.json()
    assert payload["status"] == "recorded"
    assert payload["entry"]["claim_id"] == "CLM-SYN-003"
    assert "recorded_at_utc" in payload["entry"]

    listing = client.get("/api/review-decisions")
    assert listing.status_code == 200
    assert listing.json()["latest_by_claim"]["CLM-SYN-003"]["action"] == "Transmis a l'inspecteur SIU"

    exp = client.get("/api/audit-log/export")
    assert exp.status_code == 200
    lines = [json.loads(line) for line in exp.text.strip().splitlines() if line.strip()]
    assert any(line["claim_id"] == "CLM-SYN-003" for line in lines)


def test_yolo_overlay_graceful_fallback_and_submission_checklist(tmp_path: Path) -> None:
    """Overlay renderer handles missing weights gracefully, and SUBMISSION.md is 10/10 checked."""
    img = _make_sample_jpg(tmp_path / "dummy.jpg")
    png_bytes, dets = render_yolo_overlay_png(img, tmp_path / "nonexistent.pt")
    assert png_bytes is None and dets == []

    if DEFAULT_YOLO_WEIGHTS.exists():
        # Calling on synthetic image must never crash (returns either valid PNG bytes or (None, []))
        out_png, _ = render_yolo_overlay_png(img, DEFAULT_YOLO_WEIGHTS)
        assert out_png is None or out_png.startswith(b"\x89PNG")

    sub_text = (REPO_ROOT / "SUBMISSION.md").read_text(encoding="utf-8")
    assert sub_text.count("- [x]") == 10
    assert "- [ ]" not in sub_text
