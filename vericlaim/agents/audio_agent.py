"""Audio FNOL Agent — offline WAV integrity/quality inspector with optional ASR or transcript sidecar."""

from __future__ import annotations

import array
import math
import re
import wave
from pathlib import Path
from typing import Any

from vericlaim.ontology import extract_zones, infer_event_type
from vericlaim.schemas import AttachmentKind, CanonicalAttachment, ErrorState, EvidenceItem

_AMOUNT_RE = re.compile(r"(\d[\d\s.,]{1,10})\s*(?:eur|euros?|€)", re.IGNORECASE)


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "audio"


def _inspect_wav(path: Path) -> dict[str, Any]:
    """Read PCM WAV headers and compute duration & RMS signal level using stdlib wave."""
    with wave.open(str(path), "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        n_frames = wf.getnframes()
        duration_s = round(n_frames / float(max(1, framerate)), 3)
        raw_frames = wf.readframes(min(n_frames, framerate * 30))

    rms = 0.0
    if raw_frames and sampwidth == 2:
        samples = array.array("h")
        samples.frombytes(raw_frames[: (len(raw_frames) // 2) * 2])
        if samples:
            mean_sq = sum(s * s for s in samples) / len(samples)
            rms = round(math.sqrt(mean_sq), 2)
    elif raw_frames and sampwidth == 1:
        samples_u8 = array.array("B", raw_frames)
        if samples_u8:
            mean_sq = sum((s - 128) ** 2 for s in samples_u8) / len(samples_u8)
            rms = round(math.sqrt(mean_sq) * 256.0, 2)

    return {
        "channels": n_channels,
        "sample_width_bytes": sampwidth,
        "sample_rate_hz": framerate,
        "duration_s": duration_s,
        "rms_level": rms,
    }


def _try_optional_asr(path: Path) -> tuple[str | None, str]:
    """Attempt transcript via paired sidecar (.transcript.txt) or optional installed faster_whisper."""
    sidecar = path.with_suffix(".transcript.txt")
    if sidecar.exists() and sidecar.is_file():
        text = sidecar.read_text(encoding="utf-8", errors="replace").strip()
        if text:
            return text, "audio_transcript_sidecar"

    try:
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]

        model = WhisperModel("tiny", device="cpu", compute_type="int8")
        segments, _ = model.transcribe(str(path))
        transcript = " ".join(seg.text.strip() for seg in segments if seg.text).strip()
        if transcript:
            return transcript, "faster_whisper_tiny"
    except Exception:
        pass

    return None, "asr_engine_not_installed"


def run_audio_agent(
    attachments: list[CanonicalAttachment],
) -> tuple[list[EvidenceItem], list[ErrorState]]:
    """Inspect attached FNOL audio recordings without silently dropping them."""
    audio_atts = [a for a in attachments if a.declared_kind == AttachmentKind.AUDIO]
    if not audio_atts:
        return [], []

    evidences: list[EvidenceItem] = []
    errors: list[ErrorState] = []

    for idx, att in enumerate(audio_atts, start=1):
        path = Path(att.resolved_path)
        fname = Path(att.raw_path).name
        slug = _slugify(path.stem)
        ev_id = f"ev-audio-fnol-{slug}" if idx == 1 else f"ev-audio-fnol-{idx}-{slug}"

        if not att.exists or att.error is not None:
            err = att.error or ErrorState.EXTRACTION_FAILED
            if err not in errors:
                errors.append(err)
            evidences.append(
                EvidenceItem(
                    evidence_id=f"ev-audio-error-{idx}",
                    source_type="audio",
                    source_ref=fname,
                    claim=f"Enregistrement audio {fname} inexploitable ({err.value}).",
                    confidence=1.0,
                    attributes={"error": err.value, "usable": False},
                )
            )
            continue

        wav_meta: dict[str, Any] = {}
        if path.suffix.lower() == ".wav":
            try:
                wav_meta = _inspect_wav(path)
            except Exception as exc:
                if ErrorState.EXTRACTION_FAILED not in errors:
                    errors.append(ErrorState.EXTRACTION_FAILED)
                evidences.append(
                    EvidenceItem(
                        evidence_id=f"ev-audio-error-{idx}",
                        source_type="audio",
                        source_ref=fname,
                        claim=f"Echec lecture en-tete WAV sur {fname} ({type(exc).__name__}).",
                        confidence=1.0,
                        attributes={"error": ErrorState.EXTRACTION_FAILED.value, "usable": False},
                    )
                )
                continue

            if wav_meta["duration_s"] < 0.3 or wav_meta["rms_level"] < 15.0:
                if ErrorState.LOW_QUALITY not in errors:
                    errors.append(ErrorState.LOW_QUALITY)
                evidences.append(
                    EvidenceItem(
                        evidence_id=ev_id,
                        source_type="audio",
                        source_ref=fname,
                        claim=(
                            f"Audio FNOL {fname} de qualite insuffisante "
                            f"(duree={wav_meta['duration_s']}s, RMS={wav_meta['rms_level']}). "
                            f"Revue humaine requise (Clause C-03)."
                        ),
                        confidence=0.90,
                        attributes={
                            **wav_meta,
                            "quality_status": "low_quality",
                            "usable": False,
                            "extraction_mode": "wav_quality_gate",
                        },
                    )
                )
                continue

        transcript, mode = _try_optional_asr(path)
        if transcript:
            zones = [z.value for z in extract_zones(transcript)]
            inferred_event = infer_event_type(None, transcript).value
            amt_m = _AMOUNT_RE.search(transcript)
            mentioned_eur = None
            if amt_m:
                raw_num = amt_m.group(1).replace(" ", "").replace(",", ".")
                try:
                    mentioned_eur = float(raw_num)
                except ValueError:
                    mentioned_eur = None
            evidences.append(
                EvidenceItem(
                    evidence_id=ev_id,
                    source_type="audio",
                    source_ref=fname,
                    claim=(
                        f"Declaration audio FNOL ({fname}) transcrite ({mode}) : "
                        f"evenement='{inferred_event}', zones={zones or ['unknown']}."
                    ),
                    confidence=0.84,
                    attributes={
                        **wav_meta,
                        "transcript_excerpt": transcript[:240],
                        "event_type": inferred_event,
                        "zones": zones,
                        "mentioned_amount_eur": mentioned_eur,
                        "extraction_mode": mode,
                        "usable": True,
                    },
                )
            )
        else:
            if ErrorState.MODEL_UNAVAILABLE not in errors:
                errors.append(ErrorState.MODEL_UNAVAILABLE)
            evidences.append(
                EvidenceItem(
                    evidence_id=ev_id,
                    source_type="audio",
                    source_ref=fname,
                    claim=(
                        f"Audio FNOL {fname} valide ({wav_meta.get('duration_s', '?')}s), "
                        f"mais aucun moteur de transcription ASR local n'est installe : "
                        f"orientation en revue humaine sans omission silencieuse (Clause C-03)."
                    ),
                    confidence=0.85,
                    attributes={
                        **wav_meta,
                        "extraction_mode": "wav_header_only",
                        "asr_fallback_reason": mode,
                        "usable": False,
                    },
                )
            )

    return evidences, errors
