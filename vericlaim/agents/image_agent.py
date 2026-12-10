"""Image Agent — quality gate, VehiDE YOLO26n-seg / raster forensics, and SVG structural inspector."""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from vericlaim.intake import parse_iso_date
from vericlaim.ontology import DamageSeverity, VehicleZone, extract_zones, normalize_text
from vericlaim.schemas import AttachmentKind, CanonicalAttachment, ErrorState, EvidenceItem


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "img"


def _laplacian_variance(gray: np.ndarray) -> float:
    """Pure-NumPy 3x3 discrete Laplacian variance (works even without OpenCV)."""
    g = gray.astype(np.float64)
    if g.shape[0] < 3 or g.shape[1] < 3:
        return 0.0
    lap = (
        g[:-2, 1:-1]
        + g[2:, 1:-1]
        + g[1:-1, :-2]
        + g[1:-1, 2:]
        - 4.0 * g[1:-1, 1:-1]
    )
    return float(np.var(lap))


def _compute_phash(img: Image.Image) -> str:
    """Compute 64-bit perceptual hash using imagehash if installed, else 8x8 average hash."""
    try:
        import imagehash

        return str(imagehash.phash(img))
    except ImportError:
        small = np.asarray(img.convert("L").resize((8, 8)), dtype=np.float32)
        bits = (small > small.mean()).flatten()
        val = int("".join("1" if b else "0" for b in bits), 2)
        return f"{val:016x}"


def _hamming_hex(h1: str, h2: str) -> int:
    try:
        return (int(h1, 16) ^ int(h2, 16)).bit_count()
    except ValueError:
        return 64


def _extract_exif_date(img: Image.Image) -> str | None:
    try:
        exif = img.getexif()
        raw = exif.get(36867) or exif.get(306)
        if isinstance(raw, str) and len(raw) >= 10:
            iso_candidate = raw[:10].replace(":", "-")
            parsed = parse_iso_date(iso_candidate)
            return parsed.isoformat() if parsed else None
    except Exception:
        return None
    return None


def _analyze_svg(path: Path) -> tuple[dict[str, Any], float, str]:
    text = path.read_text(encoding="utf-8")
    root = ET.fromstring(text)
    texts: list[str] = []
    has_red_damage_layer = False

    for elem in root.iter():
        tag = elem.tag.split("}")[-1].lower()
        if tag in {"title", "desc", "text"} and elem.text:
            texts.append(elem.text.strip())
        fill = (elem.attrib.get("fill") or "").lower()
        stroke = (elem.attrib.get("stroke") or "").lower()
        dash = elem.attrib.get("stroke-dasharray")
        if fill in {"#dc4b4b", "#e53935", "#ff0000", "red"} or (
            stroke in {"#a82222", "#dc4b4b"} and dash
        ):
            has_red_damage_layer = True

    combined = " | ".join(texts)
    norm = normalize_text(combined)
    no_damage = any(
        phrase in norm
        for phrase in ("sans dommage", "aucun dommage", "intact", "intacte", "no damage", "clear")
    ) and not has_red_damage_layer

    zones = extract_zones(combined) or extract_zones(path.stem)
    zone = zones[0] if zones else VehicleZone.UNKNOWN

    if no_damage:
        severity = DamageSeverity.NONE
        confidence = 0.87
        claim_text = f"L'illustration {path.name} ne montre aucun dommage notable sur la zone '{zone.value}'."
    elif has_red_damage_layer or "dommage" in norm or "damage" in norm:
        severity = DamageSeverity.SEVERE if "grave" in norm or "severe" in norm else DamageSeverity.MODERATE
        confidence = 0.90
        claim_text = (
            f"L'image synthetique {path.name} montre un dommage ({severity.value}) "
            f"sur la zone '{zone.value}'."
        )
    else:
        severity = DamageSeverity.UNKNOWN
        confidence = 0.65
        claim_text = f"Image vectorielle {path.name} analysee avec severite indeterminee."

    phash = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    try:
        import pymupdf as fitz

        doc = fitz.open(str(path))
        pix = doc[0].get_pixmap(dpi=72)
        pil_img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        phash = _compute_phash(pil_img)
        doc.close()
    except Exception:
        pass

    attrs = {
        "zone": zone.value,
        "zones": [z.value for z in zones],
        "severity": severity.value,
        "damage_detected": severity not in (DamageSeverity.NONE, DamageSeverity.UNKNOWN),
        "has_red_damage_overlay": has_red_damage_layer,
        "extraction_mode": "svg_structural",
        "phash": phash,
    }
    return attrs, confidence, claim_text


_YOLO_CACHE: dict[str, Any] = {}
VEHICLE_COCO_CLASSES: frozenset[str] = frozenset({"car", "truck", "bus", "motorcycle"})


def _load_yolo(weights: Path) -> tuple[Any | None, str | None]:
    """Load (once) the fine-tuned YOLO model. Returns (model, failure_reason)."""
    key = str(weights.resolve())
    if key in _YOLO_CACHE:
        return _YOLO_CACHE[key], None
    try:
        from ultralytics import YOLO
    except ImportError:
        return None, "ultralytics_not_installed"
    try:
        _YOLO_CACHE[key] = YOLO(str(weights))
    except Exception as exc:  # corrupted / incompatible weights
        return None, f"weights_load_error:{type(exc).__name__}"
    return _YOLO_CACHE[key], None


def _run_vehicle_gate(
    path: Path,
    gate_weights_path: Path | None,
    conf_threshold: float = 0.20,
) -> tuple[dict[str, Any] | None, str | None]:
    """Stage-1 Vehicle Presence Gate (COCO YOLO26n) to reject off-topic non-vehicle images."""
    if not gate_weights_path or not gate_weights_path.exists():
        return None, "vehicle_gate_weights_missing"
    model, reason = _load_yolo(gate_weights_path)
    if model is None:
        return None, reason
    try:
        results = model(str(path), verbose=False, device="cpu", conf=conf_threshold)
        if not results:
            return None, "vehicle_gate_empty_result"
        res = results[0]
        names = res.names or {}
        vehicle_classes: list[str] = []
        vehicle_confs: list[float] = []
        all_objects: list[str] = []
        if res.boxes is not None and len(res.boxes) > 0:
            for cls_idx, conf in zip(res.boxes.cls.tolist(), res.boxes.conf.tolist()):
                label = str(names.get(int(cls_idx), int(cls_idx)))
                all_objects.append(label)
                if label in VEHICLE_COCO_CLASSES:
                    vehicle_classes.append(label)
                    vehicle_confs.append(float(conf))
        return {
            "vehicle_detected": bool(vehicle_classes),
            "vehicle_classes": sorted(set(vehicle_classes)),
            "vehicle_gate_conf": round(max(vehicle_confs), 3) if vehicle_confs else 0.0,
            "detected_objects": sorted(set(all_objects)),
        }, None
    except Exception as exc:
        return None, f"vehicle_gate_error:{type(exc).__name__}"


def _run_yolo(path: Path, yolo_weights_path: Path | None) -> tuple[dict[str, Any] | None, str | None]:
    """Run YOLO segmentation. Returns (result, fallback_reason); never fails silently."""
    if not yolo_weights_path or not yolo_weights_path.exists():
        return None, "weights_missing"
    model, reason = _load_yolo(yolo_weights_path)
    if model is None:
        return None, reason
    try:
        results = model(str(path), verbose=False, device="cpu")
        if not results:
            return None, "empty_inference_result"
        res = results[0]
        names = res.names or {}
        classes: list[str] = []
        confs: list[float] = []
        area_ratio = 0.0
        h, w = res.orig_shape
        total_area = float(max(1, h * w))
        boxes_xyxy: list[list[float]] = []
        if res.boxes is not None and len(res.boxes) > 0:
            for cls_idx, conf, xyxy in zip(
                res.boxes.cls.tolist(), res.boxes.conf.tolist(), res.boxes.xyxy.tolist()
            ):
                classes.append(str(names.get(int(cls_idx), int(cls_idx))))
                confs.append(float(conf))
                boxes_xyxy.append(xyxy)
        # Prefer exact non-overlapping union of segmentation masks over summing overlapping boxes
        if classes and res.masks is not None and res.masks.data is not None and len(res.masks.data) > 0:
            union_mask = (res.masks.data.detach().cpu().numpy() > 0.5).any(axis=0)
            area_ratio = float(union_mask.mean())
        elif boxes_xyxy:
            # Non-overlapping rasterized union on a downsampled grid avoids >1.0 box overlap inflation
            gh, gw = min(h, 256), min(w, 256)
            grid = np.zeros((gh, gw), dtype=bool)
            sx, sy = gw / max(1, w), gh / max(1, h)
            for x1, y1, x2, y2 in boxes_xyxy:
                ix1, ix2 = max(0, int(x1 * sx)), min(gw, max(1, int(x2 * sx)))
                iy1, iy2 = max(0, int(y1 * sy)), min(gh, max(1, int(y2 * sy)))
                grid[iy1:iy2, ix1:ix2] = True
            area_ratio = float(grid.mean())
        if not classes:
            severity = DamageSeverity.NONE
        elif area_ratio >= 0.18:
            severity = DamageSeverity.SEVERE
        elif area_ratio >= 0.04:
            severity = DamageSeverity.MODERATE
        else:
            severity = DamageSeverity.MINOR
        return {
            "damage_classes": sorted(set(classes)),
            "n_detections": len(classes),
            "damage_area_ratio": round(min(1.0, area_ratio), 4),
            "severity": severity.value,
            "damage_detected": bool(classes),
            "confidence": round(float(np.mean(confs)) if confs else 0.85, 3),
            "extraction_mode": "yolo_seg_vehide",
        }, None
    except Exception as exc:
        return None, f"inference_error:{type(exc).__name__}"


def _analyze_raster(
    path: Path,
    yolo_weights_path: Path | None,
    vision_backend: str = "auto",
    vehicle_gate_weights_path: Path | None = None,
) -> tuple[dict[str, Any], float, str, ErrorState | None]:
    with Image.open(path) as raw_img:
        exif_date = _extract_exif_date(raw_img)
        rgb = raw_img.convert("RGB")
        gray = np.asarray(raw_img.convert("L"), dtype=np.float32)

    height, width = gray.shape
    blur_var = _laplacian_variance(gray)
    brightness = float(gray.mean())
    phash = _compute_phash(rgb)
    zones = extract_zones(path.stem)
    zone = zones[0] if zones else VehicleZone.UNKNOWN

    if min(width, height) < 160 or blur_var < 25.0 or brightness < 18.0 or brightness > 250.0:
        attrs = {
            "zone": zone.value,
            "severity": DamageSeverity.UNKNOWN.value,
            "damage_detected": False,
            "blur_laplacian_var": round(blur_var, 2),
            "brightness_mean": round(brightness, 2),
            "resolution": [width, height],
            "quality_status": "low_quality",
            "phash": phash,
            "exif_date": exif_date,
            "extraction_mode": "opencv_quality_gate",
        }
        claim_text = (
            f"Qualite d'image insuffisante pour {path.name} "
            f"(variance Laplacien={blur_var:.1f}, luminosite={brightness:.1f}, {width}x{height})."
        )
        return attrs, 0.35, claim_text, ErrorState.LOW_QUALITY

    gate_out: dict[str, Any] | None = None
    gate_skip: dict[str, Any] = {}
    if vision_backend != "heuristic" and vehicle_gate_weights_path is not None:
        gate_out, gate_reason = _run_vehicle_gate(path, vehicle_gate_weights_path)
        if gate_out is None and gate_reason:
            gate_skip = {"vehicle_gate_skipped_reason": gate_reason}
        if gate_out is not None and not gate_out["vehicle_detected"]:
            detected = gate_out["detected_objects"]
            attrs = {
                "zone": zone.value,
                "zones": [z.value for z in zones],
                "severity": DamageSeverity.UNKNOWN.value,
                "damage_detected": False,
                "vehicle_detected": False,
                "vehicle_classes": [],
                "vehicle_gate_conf": 0.0,
                "detected_objects": detected,
                "blur_laplacian_var": round(blur_var, 2),
                "brightness_mean": round(brightness, 2),
                "resolution": [width, height],
                "quality_status": "no_vehicle_detected",
                "phash": phash,
                "exif_date": exif_date,
                "extraction_mode": "yolo_vehicle_gate",
            }
            if detected:
                claim_text = (
                    f"Aucun vehicule detecte sur {path.name} (Stage-1 Vehicle Gate ; objets detectes : "
                    f"{', '.join(detected)}). Piece hors-sujet renvoyee en revue humaine (Clause C-03)."
                )
            else:
                claim_text = (
                    f"Aucun vehicule identifiable sur {path.name} (Stage-1 Vehicle Gate). "
                    f"Piece inexploitable renvoyee en revue humaine (Clause C-03)."
                )
            return attrs, 0.90, claim_text, ErrorState.LOW_QUALITY

    yolo_out, fallback_reason = (None, "heuristic_backend_selected")
    if vision_backend != "heuristic":
        yolo_out, fallback_reason = _run_yolo(path, yolo_weights_path)
    if yolo_out is not None:
        conf = float(yolo_out.pop("confidence"))
        gate_meta: dict[str, Any] = {}
        if gate_out is not None:
            gate_meta = {
                "vehicle_detected": True,
                "vehicle_classes": gate_out["vehicle_classes"],
                "vehicle_gate_conf": gate_out["vehicle_gate_conf"],
            }
        attrs = {
            "zone": zone.value,
            "zones": [z.value for z in zones],
            "blur_laplacian_var": round(blur_var, 2),
            "brightness_mean": round(brightness, 2),
            "resolution": [width, height],
            "quality_status": "ok",
            "phash": phash,
            "exif_date": exif_date,
            **gate_meta,
            **gate_skip,
            **yolo_out,
        }
        claim_text = (
            f"Photo {path.name} analysee par YOLO-seg (VehiDE) : severite='{attrs['severity']}', "
            f"classes={attrs['damage_classes']}."
        )
        return attrs, conf, claim_text, None

    arr = np.asarray(rgb, dtype=np.float32)
    red_dominance = float(np.mean((arr[:, :, 0] - arr[:, :, 1] > 55) & (arr[:, :, 0] > 140)))
    if red_dominance >= 0.08:
        severity = DamageSeverity.SEVERE
    elif red_dominance >= 0.015:
        severity = DamageSeverity.MODERATE
    elif red_dominance >= 0.003:
        severity = DamageSeverity.MINOR
    else:
        severity = DamageSeverity.NONE

    attrs = {
        "zone": zone.value,
        "zones": [z.value for z in zones],
        "severity": severity.value,
        "damage_detected": severity != DamageSeverity.NONE,
        "anomaly_ratio": round(red_dominance, 4),
        "blur_laplacian_var": round(blur_var, 2),
        "brightness_mean": round(brightness, 2),
        "resolution": [width, height],
        "quality_status": "ok",
        "phash": phash,
        "exif_date": exif_date,
        "extraction_mode": "raster_heuristic",
        "vision_fallback_reason": fallback_reason,
        **gate_skip,
    }
    claim_text = (
        f"Image {path.name} validee (qualite OK) : zone='{zone.value}', severite='{severity.value}'."
    )
    return attrs, 0.80, claim_text, None


def run_image_agent(
    claim_id: str,
    attachments: list[CanonicalAttachment],
    known_phashes: dict[str, str] | None = None,
    yolo_weights_path: Path | None = None,
    vision_backend: str = "auto",
    vehicle_gate_weights_path: Path | None = None,
) -> tuple[list[EvidenceItem], list[ErrorState]]:
    """Inspect all image attachments and return structured EvidenceItems + encountered error states."""
    evidences: list[EvidenceItem] = []
    errors: list[ErrorState] = []
    phash_registry = known_phashes if known_phashes is not None else {}

    img_atts = [a for a in attachments if a.declared_kind == AttachmentKind.IMAGE]
    for idx, att in enumerate(img_atts, start=1):
        path = Path(att.resolved_path)
        slug = _slugify(path.stem)
        ev_id = f"ev-image-{slug}" if idx == 1 or len(img_atts) <= 4 else f"ev-image-{idx}-{slug}"

        if not att.exists or att.error is not None:
            err = att.error or ErrorState.EXTRACTION_FAILED
            if err not in errors:
                errors.append(err)
            evidences.append(
                EvidenceItem(
                    evidence_id=f"ev-image-error-{idx}",
                    source_type="image",
                    source_ref=Path(att.raw_path).name,
                    claim=f"Impossible d'exploiter l'image {Path(att.raw_path).name} ({err.value}).",
                    confidence=1.0,
                    attributes={"error": err.value, "usable": False},
                )
            )
            continue

        try:
            if path.suffix.lower() == ".svg":
                attrs, conf, claim_text = _analyze_svg(path)
                err = None
            else:
                attrs, conf, claim_text, err = _analyze_raster(
                    path,
                    yolo_weights_path,
                    vision_backend,
                    vehicle_gate_weights_path=vehicle_gate_weights_path,
                )
        except Exception as exc:
            err = ErrorState.EXTRACTION_FAILED
            if err not in errors:
                errors.append(err)
            evidences.append(
                EvidenceItem(
                    evidence_id=f"ev-image-error-{idx}",
                    source_type="image",
                    source_ref=path.name,
                    claim=f"Echec d'analyse sur l'image {path.name}: {type(exc).__name__}.",
                    confidence=1.0,
                    attributes={"error": err.value, "usable": False},
                )
            )
            continue

        if err and err not in errors:
            errors.append(err)

        phash = attrs.get("phash")
        duplicate_claim: str | None = None
        if isinstance(phash, str) and path.suffix.lower() != ".svg":
            for prev_hash, prev_claim_id in phash_registry.items():
                if prev_claim_id != claim_id and _hamming_hex(phash, prev_hash) <= 4:
                    duplicate_claim = prev_claim_id
                    break
            phash_registry.setdefault(phash, claim_id)
        if duplicate_claim:
            attrs["duplicate_of_claim_id"] = duplicate_claim

        attrs["usable"] = err is None
        evidences.append(
            EvidenceItem(
                evidence_id=ev_id,
                source_type="image",
                source_ref=f"{path.name}#{attrs.get('zone', 'view')}",
                claim=claim_text,
                confidence=conf,
                attributes=attrs,
            )
        )

    return evidences, errors
