"""Canonical Intake & Validation Adapter supporting Format A (sample-claim) and Format B (synthetic-dataset)."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from datetime import date, datetime
from pathlib import Path
from typing import Any

import filetype

from vericlaim.ontology import (
    EventType,
    extract_zones,
    infer_event_type,
    normalize_coverages,
)
from vericlaim.schemas import (
    AttachmentKind,
    CanonicalAttachment,
    CanonicalClaim,
    CanonicalPolicy,
    ErrorState,
)

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".svg"}
_DOC_EXTS = {".pdf", ".txt", ".md"}
_AUDIO_EXTS = {".wav", ".mp3", ".ogg", ".m4a"}


def parse_iso_date(raw: str | None) -> date | None:
    """Parse YYYY-MM-DD or DD/MM/YYYY safely."""
    if not raw or not isinstance(raw, str):
        return None
    cleaned = raw.strip()[:10]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def load_policy_index(policies_path: Path | None) -> dict[str, dict[str, Any]]:
    """Load policies.json into a lookup dictionary keyed by policy_id."""
    if not policies_path or not policies_path.exists():
        return {}
    records = json.loads(policies_path.read_text(encoding="utf-8"))
    return {rec["policy_id"]: rec for rec in records if isinstance(rec, dict) and "policy_id" in rec}


def _resolve_policy(raw_claim: dict[str, Any], policy_index: dict[str, dict[str, Any]]) -> CanonicalPolicy:
    inline = raw_claim.get("policy")
    if isinstance(inline, dict):
        pid = str(inline.get("policy_id", "UNKNOWN"))
        ext = policy_index.get(pid, {})
        raw_cov = inline.get("coverage") or ext.get("coverage")
        return CanonicalPolicy(
            policy_id=pid,
            product=str(inline.get("product") or ext.get("product") or "auto-inline"),
            effective_from=parse_iso_date(inline.get("effective_from") or ext.get("effective_from")),
            effective_to=parse_iso_date(inline.get("effective_to") or ext.get("effective_to")),
            coverages=normalize_coverages(raw_cov),
            deductible_eur=float(inline.get("deductible_eur", ext.get("deductible_eur", 0.0))),
            found=True,
        )

    pid = str(raw_claim.get("policy_id", ""))
    ext = policy_index.get(pid)
    if not ext:
        return CanonicalPolicy(policy_id=pid or "MISSING", found=False)
    return CanonicalPolicy(
        policy_id=pid,
        product=str(ext.get("product", "auto-synthetic")),
        effective_from=parse_iso_date(ext.get("effective_from")),
        effective_to=parse_iso_date(ext.get("effective_to")),
        coverages=normalize_coverages(ext.get("coverage")),
        deductible_eur=float(ext.get("deductible_eur", 0.0)),
        found=True,
    )


def _infer_kind(path: Path, declared_type: str | None) -> AttachmentKind:
    if declared_type in ("image", "pdf", "audio"):
        return AttachmentKind(declared_type)
    ext = path.suffix.lower()
    if ext in _IMAGE_EXTS:
        return AttachmentKind.IMAGE
    if ext in _DOC_EXTS:
        return AttachmentKind.PDF
    if ext in _AUDIO_EXTS:
        return AttachmentKind.AUDIO
    return AttachmentKind.UNKNOWN


def _validate_file_bytes(path: Path, kind: AttachmentKind) -> tuple[str | None, ErrorState | None]:
    data = path.read_bytes()
    if not data:
        return None, ErrorState.EXTRACTION_FAILED
    ext = path.suffix.lower()
    if ext == ".svg":
        try:
            text = data.decode("utf-8")
            root = ET.fromstring(text)
            if "svg" not in root.tag.lower():
                return "application/xml", ErrorState.INVALID_INPUT
            return "image/svg+xml", None
        except (UnicodeDecodeError, ET.ParseError):
            return None, ErrorState.INVALID_INPUT
    if ext == ".pdf":
        if not data.lstrip().startswith(b"%PDF-"):
            return None, ErrorState.INVALID_INPUT
        return "application/pdf", None
    if ext in {".txt", ".md"}:
        if b"\x00" in data[:1024]:
            return None, ErrorState.INVALID_INPUT
        try:
            data.decode("utf-8")
            return "text/plain", None
        except UnicodeDecodeError:
            return None, ErrorState.EXTRACTION_FAILED
    if ext == ".wav":
        if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
            return None, ErrorState.INVALID_INPUT
        return "audio/wav", None
    guessed = filetype.guess(data)
    mime = guessed.mime if guessed else None
    if kind == AttachmentKind.IMAGE and (not mime or not mime.startswith("image/")):
        return mime, ErrorState.INVALID_INPUT
    if kind == AttachmentKind.AUDIO and (not mime or not mime.startswith("audio/")):
        return mime, ErrorState.INVALID_INPUT
    if kind == AttachmentKind.UNKNOWN:
        return mime, ErrorState.INVALID_INPUT
    return mime, None


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _inspect_attachments(
    raw_list: Any,
    base_dir: Path,
    allowed_root: Path | None = None,
) -> list[CanonicalAttachment]:
    if not isinstance(raw_list, list):
        return []
    results: list[CanonicalAttachment] = []
    safe_parent = base_dir.resolve().parent
    for entry in raw_list:
        if isinstance(entry, str):
            raw_path, declared_type = entry, None
        elif isinstance(entry, dict) and "path" in entry:
            raw_path, declared_type = str(entry["path"]), entry.get("type")
        else:
            continue
        raw_p = Path(raw_path)
        resolved = (base_dir / raw_path).resolve()
        kind = _infer_kind(resolved, declared_type)

        # Boundary-1 path-traversal guard: reject escapes outside allowed_root (or relative '..' escapes above base_dir.parent)
        escapes_allowed = allowed_root is not None and not _is_within(resolved, allowed_root)
        escapes_relative = (
            allowed_root is None
            and not raw_p.is_absolute()
            and ".." in raw_p.parts
            and not _is_within(resolved, safe_parent)
        )
        if escapes_allowed or escapes_relative:
            results.append(
                CanonicalAttachment(
                    raw_path=raw_path,
                    resolved_path=str(resolved),
                    declared_kind=kind,
                    exists=False,
                    error=ErrorState.INVALID_INPUT,
                )
            )
            continue

        if not resolved.exists() or not resolved.is_file():
            results.append(
                CanonicalAttachment(
                    raw_path=raw_path,
                    resolved_path=str(resolved),
                    declared_kind=kind,
                    exists=False,
                    error=ErrorState.MISSING_REQUIRED_DOCUMENT,
                )
            )
            continue
        mime, err = _validate_file_bytes(resolved, kind)
        results.append(
            CanonicalAttachment(
                raw_path=raw_path,
                resolved_path=str(resolved),
                declared_kind=kind,
                detected_mime=mime,
                exists=True,
                size_bytes=resolved.stat().st_size,
                error=err,
            )
        )
    return results


def _check_required_attachments(
    event_type: EventType,
    attachments: list[CanonicalAttachment],
) -> list[str]:
    valid_kinds = {a.declared_kind for a in attachments if a.exists and a.error is None}
    missing: list[str] = []
    if event_type == EventType.COLLISION:
        if AttachmentKind.IMAGE not in valid_kinds:
            missing.append("damage_image")
        if AttachmentKind.PDF not in valid_kinds:
            missing.append("repair_estimate_document")
    elif event_type == EventType.GLASS and AttachmentKind.IMAGE not in valid_kinds:
        missing.append("damage_image")
    elif event_type == EventType.THEFT and AttachmentKind.PDF not in valid_kinds:
        missing.append("police_report_document")
    return missing


def adapt_claim(
    raw_claim: dict[str, Any],
    base_dir: Path,
    policy_index: dict[str, dict[str, Any]] | None = None,
    allowed_root: Path | None = None,
) -> CanonicalClaim:
    """Validate and normalize a Format A or Format B claim dict into CanonicalClaim."""
    errors: list[ErrorState] = []
    notes: list[str] = []
    claim_id = str(raw_claim.get("claim_id") or "").strip()
    if not claim_id:
        claim_id = "CLM-INVALID"
        errors.append(ErrorState.INVALID_INPUT)
        notes.append("Identifiant claim_id manquant.")

    incident = raw_claim.get("incident") if isinstance(raw_claim.get("incident"), dict) else {}
    raw_date = incident.get("date")
    inc_date = parse_iso_date(raw_date)
    if not inc_date:
        errors.append(ErrorState.INVALID_INPUT)
        notes.append(f"Date de sinistre invalide ou absente: {raw_date!r}.")

    raw_amount = raw_claim.get("estimated_amount_eur", incident.get("estimated_amount_eur"))
    amount_eur: float | None = None
    if raw_amount is not None:
        try:
            amount_eur = float(raw_amount)
            if amount_eur <= 0:
                errors.append(ErrorState.INVALID_INPUT)
                notes.append(f"Montant declare non positif: {amount_eur}.")
        except (TypeError, ValueError):
            errors.append(ErrorState.INVALID_INPUT)
            notes.append(f"Montant declare non numerique: {raw_amount!r}.")

    description = str(incident.get("description") or "").strip()
    declared_type = incident.get("type")
    event_type = infer_event_type(declared_type, description)
    policy = _resolve_policy(raw_claim, policy_index or {})
    if not policy.found:
        errors.append(ErrorState.INVALID_INPUT)
        notes.append(f"Police {policy.policy_id} introuvable.")

    attachments = _inspect_attachments(
        raw_claim.get("attachments", []),
        base_dir,
        allowed_root=allowed_root,
    )
    for att in attachments:
        if att.error and att.error not in errors:
            errors.append(att.error)
            notes.append(f"Piece {att.raw_path}: etat {att.error.value}.")

    missing = _check_required_attachments(event_type, attachments)
    if missing and ErrorState.MISSING_REQUIRED_DOCUMENT not in errors:
        errors.append(ErrorState.MISSING_REQUIRED_DOCUMENT)
        notes.append(f"Pieces obligatoires manquantes pour {event_type.value}: {', '.join(missing)}.")

    return CanonicalClaim(
        claim_id=claim_id,
        declared_at=raw_claim.get("declared_at"),
        incident_date=inc_date,
        raw_incident_date=str(raw_date) if raw_date is not None else None,
        declared_event_type=str(declared_type) if declared_type else None,
        canonical_event_type=event_type,
        description=description,
        location=incident.get("location"),
        declared_zones=extract_zones(description),
        estimated_amount_eur=amount_eur,
        reported_by=str(raw_claim.get("reported_by", "policyholder")),
        policy=policy,
        attachments=attachments,
        missing_required_kinds=missing,
        intake_errors=errors,
        intake_notes=notes,
    )
