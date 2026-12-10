"""Unbiased, non-circular synthetic benchmark generator (100 dev + 300 frozen hidden_test).

Key methodological fixes:
- Equalized policy-age distribution (POL-BM-FULL vs POL-BM-NEW) across honest and fraud scenarios
  to prevent shortcut learning ('new policy == fraud').
- Embedded real JPEG EXIF DateTimeOriginal metadata so all 8 fraud features are exercised.
- Included latent paper-consistent staged fraud (~16% of fraud positives) and innocent clerical/EXIF
  anomalies so ROC-AUC < 1.0 and both False Positives and False Negatives exist realistically.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf as fitz
from PIL import Image, ImageDraw, ImageFilter

from vericlaim.orchestrator import REPO_ROOT

BENCH_DIR = REPO_ROOT / "data" / "benchmark"


def _draw_car_image(
    path: Path,
    *,
    severity: str,
    seed: int,
    blur_radius: float = 0.0,
    exif_datetime: str | None = None,
) -> None:
    rng = random.Random(seed)
    img = Image.new("RGB", (420, 280), color=(215 + rng.randint(-10, 10), 222, 230))
    draw = ImageDraw.Draw(img)
    for x in range(30, 390, 24):
        draw.line([(x, 60), (x, 230)], fill=(38, 52, 68), width=2)
    for y in range(60, 230, 22):
        draw.line([(30, y), (390, y)], fill=(38, 52, 68), width=2)
    for _ in range(16):
        px, py = rng.randint(35, 380), rng.randint(65, 225)
        draw.ellipse([px, py, px + 14, py + 14], fill=(rng.randint(45, 165), 140, 175))

    if severity == "severe":
        draw.rectangle([100, 80, 320, 215], fill=(228, 38, 38), outline=(95, 12, 12), width=4)
    elif severity == "moderate":
        draw.rectangle([155, 110, 255, 185], fill=(225, 42, 42), outline=(95, 12, 12), width=3)
    elif severity == "minor":
        draw.rectangle([190, 135, 225, 160], fill=(222, 48, 48))

    if blur_radius > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))

    if exif_datetime and path.suffix.lower() in {".jpg", ".jpeg"}:
        exif = Image.Exif()
        exif[36867] = exif_datetime  # DateTimeOriginal
        exif[306] = exif_datetime
        img.save(path, format="JPEG", quality=92, exif=exif.tobytes())
    else:
        fmt = "JPEG" if path.suffix.lower() in {".jpg", ".jpeg"} else "PNG"
        img.save(path, format=fmt)


def _write_estimate_pdf(
    path: Path,
    *,
    amount_eur: int,
    est_date: str,
    zone_text: str,
    corrupted: bool = False,
    ocr_typo: bool = False,
) -> None:
    if corrupted:
        path.write_bytes(b"CORRUPTED_NON_PDF_PAYLOAD_001")
        return
    doc = fitz.open()
    page = doc.new_page()
    amt_str = f"{amount_eur} EUR" if not ocr_typo else "18S0 EUR"
    body = (
        "DEVIS DE REPARATION SYNTHETIQUE\n"
        f"Reference: DEV-{path.stem.upper()}\n"
        f"Zone: {zone_text}\n"
        f"Montant total TTC: {amt_str}\n"
        f"Date du devis: {est_date}\n"
    )
    page.insert_text((48, 72), body, fontsize=11)
    doc.save(str(path))
    doc.close()


def _sample_collision_policy(rng: random.Random) -> str:
    """Identical marginal policy distribution (78% mature, 22% new) for BOTH honest & fraud claims."""
    return "POL-BM-NEW" if rng.random() < 0.22 else "POL-BM-FULL"


def _sample_declared_at(rng: random.Random, inc_day: int, is_late_bias: bool = False) -> str:
    lag = rng.randint(8, 32) if is_late_bias else rng.randint(1, 22)
    total_day = inc_day + lag
    month = 11 if total_day <= 30 else 12
    day = total_day if total_day <= 30 else total_day - 30
    return f"2026-{month:02d}-{min(28, day):02d}T10:00:00Z"


def generate_benchmark(seed: int = 20261209, total_cases: int = 400, dev_cases: int = 100) -> dict[str, Any]:
    """Generate 400 perturbed claims (100 dev + 300 frozen hidden_test)."""
    rng = random.Random(seed)
    np.random.seed(seed)
    assets_dir = BENCH_DIR / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    policies = [
        {
            "policy_id": "POL-BM-FULL",
            "product": "auto-omnium",
            "effective_from": "2026-01-01",
            "effective_to": "2026-12-31",
            "coverage": ["collision_damage", "theft", "glass"],
            "deductible_eur": 300,
        },
        {
            "policy_id": "POL-BM-NEW",
            "product": "auto-standard",
            "effective_from": "2026-11-10",
            "effective_to": "2027-05-10",
            "coverage": ["collision_damage"],
            "deductible_eur": 500,
        },
        {
            "policy_id": "POL-BM-RC",
            "product": "auto-tiers",
            "effective_from": "2026-01-01",
            "effective_to": "2026-12-31",
            "coverage": ["third_party_liability"],
            "deductible_eur": 0,
        },
    ]
    (BENCH_DIR / "policies.json").write_text(json.dumps(policies, indent=2), encoding="utf-8")

    shared_dup_img = assets_dir / "shared-dup-front-left.jpg"
    _draw_car_image(shared_dup_img, severity="moderate", seed=99999, exif_datetime="2026:11:02 09:30:00")

    scenarios = [
        "clean_covered",           # 28% (honest)
        "legit_high_cost",         # 8%  (honest expensive severe crash)
        "borderline_noise",        # 7%  (honest 1.25x-1.48x overestimate)
        "clerical_or_clock_error", # 4%  (honest claimant with garage date typo / wrong camera EXIF clock -> real FP!)
        "excluded_mechanical",     # 12% (honest excluded peril)
        "uncovered_policy_or_exp", # 8%  (honest uncovered / expired)
        "missing_or_low_quality",  # 13% (missing PDF / blurry / corrupt / OCR typo)
        "fraud_pre_date_or_infl",  # 9%  (fraud: pre-incident invoice or >2.2x padding)
        "fraud_exif_dup_or_zone",  # 6%  (fraud: backdated EXIF, duplicate pHash, or mismatched zone)
        "subtle_opportunistic",    # 2%  (fraud: moderate padding + severity mismatch)
        "latent_staged_fraud",     # 3%  (fraud: staged collision with consistent paper dates/amounts -> real FN!)
    ]
    weights = [0.28, 0.08, 0.07, 0.04, 0.12, 0.08, 0.13, 0.09, 0.06, 0.02, 0.03]

    records: list[dict[str, Any]] = []
    for i in range(1, total_cases + 1):
        split = "dev" if i <= dev_cases else "hidden_test"
        cid = f"CLM-BM-{i:03d}"
        scen = rng.choices(scenarios, weights=weights, k=1)[0]

        img_file = assets_dir / f"{cid}-left-side.jpg"
        pdf_file = assets_dir / f"{cid}-estimate.pdf"
        pol_cov = _sample_collision_policy(rng)

        if scen == "clean_covered":
            amt = rng.randint(1100, 3400)
            form_amt = int(amt * rng.uniform(0.94, 1.12))
            _draw_car_image(img_file, severity="moderate", seed=i, exif_datetime="2026:11:17 14:20:00")
            _write_estimate_pdf(pdf_file, amount_eur=amt, est_date="2026-11-19", zone_text="portiere avant gauche")
            claim = {
                "claim_id": cid,
                "policy_id": pol_cov,
                "declared_at": _sample_declared_at(rng, 17),
                "incident": {"date": "2026-11-17", "type": "collision", "description": "Choc lateral gauche en stationnement."},
                "estimated_amount_eur": form_amt,
                "attachments": [f"assets/{img_file.name}", f"assets/{pdf_file.name}"],
            }
            label = {"coverage_decision": "covered", "route": "automatic", "is_fraud": 0}

        elif scen == "legit_high_cost":
            amt = rng.randint(6200, 9500)
            form_amt = int(amt * rng.uniform(0.95, 1.10))
            _draw_car_image(img_file, severity="severe", seed=i, exif_datetime="2026:11:19 18:10:00")
            _write_estimate_pdf(pdf_file, amount_eur=amt, est_date="2026-11-21", zone_text="aile avant gauche et portiere avant gauche")
            claim = {
                "claim_id": cid,
                "policy_id": pol_cov,
                "declared_at": _sample_declared_at(rng, 19),
                "incident": {"date": "2026-11-19", "type": "collision", "description": "Major lateral left impact on highway."},
                "estimated_amount_eur": form_amt,
                "attachments": [f"assets/{img_file.name}", f"assets/{pdf_file.name}"],
            }
            label = {"coverage_decision": "covered", "route": "automatic", "is_fraud": 0}

        elif scen == "borderline_noise":
            amt = rng.randint(1400, 2800)
            form_amt = int(amt * rng.uniform(1.25, 1.48))
            _draw_car_image(img_file, severity="moderate", seed=i, exif_datetime="2026:11:16 11:00:00")
            _write_estimate_pdf(pdf_file, amount_eur=amt, est_date="2026-11-18", zone_text="portiere avant gauche")
            claim = {
                "claim_id": cid,
                "policy_id": pol_cov,
                "declared_at": _sample_declared_at(rng, 16),
                "incident": {"date": "2026-11-16", "type": "collision", "description": "Lateral left impact."},
                "estimated_amount_eur": form_amt,
                "attachments": [f"assets/{img_file.name}", f"assets/{pdf_file.name}"],
            }
            label = {"coverage_decision": "covered", "route": "automatic", "is_fraud": 0}

        elif scen == "clerical_or_clock_error":
            # Innocent claimant with garage date typo, misconfigured dashcam EXIF clock, or 2.1x rough guess -> Real False Positive
            amt = rng.randint(1300, 2200)
            kind = rng.choice(["date_typo", "camera_clock_reset", "rough_guess"])
            est_dt = "2026-11-16" if kind == "date_typo" else "2026-11-19"
            exif_dt = "2025:01:01 00:00:00" if kind == "camera_clock_reset" else "2026:11:17 15:00:00"
            form_amt = int(amt * 2.15) if kind == "rough_guess" else amt
            _draw_car_image(img_file, severity="moderate", seed=i, exif_datetime=exif_dt)
            _write_estimate_pdf(pdf_file, amount_eur=amt, est_date=est_dt, zone_text="portiere avant gauche")
            claim = {
                "claim_id": cid,
                "policy_id": pol_cov,
                "declared_at": _sample_declared_at(rng, 17),
                "incident": {"date": "2026-11-17", "type": "collision", "description": "Choc lateral gauche."},
                "estimated_amount_eur": form_amt,
                "attachments": [f"assets/{img_file.name}", f"assets/{pdf_file.name}"],
            }
            label = {"coverage_decision": "covered", "route": "automatic", "is_fraud": 0}

        elif scen == "excluded_mechanical":
            amt = rng.randint(1800, 4500)
            _write_estimate_pdf(pdf_file, amount_eur=amt, est_date="2026-11-12", zone_text="portiere avant gauche")
            claim = {
                "claim_id": cid,
                "policy_id": rng.choice(["POL-BM-FULL", "POL-BM-RC"]),
                "incident": {"date": "2026-11-22", "type": "mechanical_failure", "description": "Panne moteur interne sans choc."},
                "estimated_amount_eur": amt + 400,
                "attachments": [f"assets/{pdf_file.name}"],
            }
            label = {"coverage_decision": "not_covered", "route": "automatic", "is_fraud": 0}

        elif scen == "uncovered_policy_or_exp":
            out_of_period = rng.random() < 0.5
            inc_dt = "2025-11-15" if out_of_period else "2026-11-15"
            pol_id = "POL-BM-FULL" if out_of_period else "POL-BM-RC"
            _draw_car_image(img_file, severity="moderate", seed=i)
            _write_estimate_pdf(pdf_file, amount_eur=1600, est_date="2026-11-17", zone_text="portiere avant gauche")
            claim = {
                "claim_id": cid,
                "policy_id": pol_id,
                "incident": {"date": inc_dt, "type": "collision", "description": "Choc lateral gauche."},
                "estimated_amount_eur": 1600,
                "attachments": [f"assets/{img_file.name}", f"assets/{pdf_file.name}"],
            }
            label = {"coverage_decision": "not_covered", "route": "automatic", "is_fraud": 0}

        elif scen == "missing_or_low_quality":
            mode = rng.choice(["missing_pdf", "blurry_img", "corrupt_pdf", "ocr_typo"])
            if mode == "missing_pdf":
                _draw_car_image(img_file, severity="moderate", seed=i)
                atts = [f"assets/{img_file.name}"]
            elif mode == "blurry_img":
                _draw_car_image(img_file, severity="moderate", seed=i, blur_radius=11.0)
                _write_estimate_pdf(pdf_file, amount_eur=1900, est_date="2026-11-19", zone_text="portiere avant gauche")
                atts = [f"assets/{img_file.name}", f"assets/{pdf_file.name}"]
            elif mode == "corrupt_pdf":
                _draw_car_image(img_file, severity="moderate", seed=i)
                _write_estimate_pdf(pdf_file, amount_eur=1900, est_date="2026-11-19", zone_text="portiere avant gauche", corrupted=True)
                atts = [f"assets/{img_file.name}", f"assets/{pdf_file.name}"]
            else:
                _draw_car_image(img_file, severity="moderate", seed=i)
                _write_estimate_pdf(pdf_file, amount_eur=1900, est_date="2026-11-19", zone_text="portiere avant gauche", ocr_typo=True)
                atts = [f"assets/{img_file.name}", f"assets/{pdf_file.name}"]
            claim = {
                "claim_id": cid,
                "policy_id": pol_cov,
                "incident": {"date": "2026-11-17", "type": "collision", "description": "Choc lateral gauche."},
                "estimated_amount_eur": 1900,
                "attachments": atts,
            }
            label = {"coverage_decision": "undetermined", "route": "human_review", "is_fraud": 0}

        elif scen == "fraud_pre_date_or_infl":
            amt = rng.randint(1300, 2200)
            pre_date = rng.random() < 0.65
            est_dt = "2026-11-05" if pre_date else "2026-11-22"
            infl = rng.uniform(2.3, 5.0) if not pre_date or rng.random() < 0.5 else 1.20
            _draw_car_image(img_file, severity="minor", seed=i, exif_datetime="2026:11:20 16:00:00")
            _write_estimate_pdf(pdf_file, amount_eur=amt, est_date=est_dt, zone_text="portiere avant gauche")
            claim = {
                "claim_id": cid,
                "policy_id": pol_cov,
                "declared_at": _sample_declared_at(rng, 20, is_late_bias=True),
                "incident": {"date": "2026-11-20", "type": "collision", "description": "Major damage after alleged overnight collision."},
                "estimated_amount_eur": int(amt * infl),
                "attachments": [f"assets/{img_file.name}", f"assets/{pdf_file.name}"],
            }
            label = {"coverage_decision": "undetermined", "route": "fraud_review", "is_fraud": 1}

        elif scen == "fraud_exif_dup_or_zone":
            sub = rng.choice(["exif_old", "dup_phash", "zone_mismatch"])
            if sub == "dup_phash":
                chosen_img = f"assets/{shared_dup_img.name}"
                desc = "Choc lateral gauche."
                zone_txt = "portiere avant gauche"
            elif sub == "exif_old":
                _draw_car_image(img_file, severity="moderate", seed=i, exif_datetime="2026:09:14 12:00:00")
                chosen_img = f"assets/{img_file.name}"
                desc = "Choc lateral gauche."
                zone_txt = "portiere avant gauche"
            else:
                _draw_car_image(img_file, severity="moderate", seed=i, exif_datetime="2026:11:19 12:00:00")
                chosen_img = f"assets/{img_file.name}"
                desc = "Rear bumper impact at traffic light."
                zone_txt = "pare-chocs arriere"
            _write_estimate_pdf(pdf_file, amount_eur=2400, est_date="2026-11-21", zone_text=zone_txt)
            claim = {
                "claim_id": cid,
                "policy_id": pol_cov,
                "declared_at": _sample_declared_at(rng, 19, is_late_bias=True),
                "incident": {"date": "2026-11-19", "type": "collision", "description": desc},
                "estimated_amount_eur": 2450,
                "attachments": [chosen_img, f"assets/{pdf_file.name}"],
            }
            label = {"coverage_decision": "undetermined", "route": "fraud_review", "is_fraud": 1}

        elif scen == "subtle_opportunistic":
            amt = rng.randint(1800, 2600)
            mult = rng.uniform(1.55, 1.95)
            _draw_car_image(img_file, severity="minor", seed=i, exif_datetime="2026:11:15 08:40:00")
            _write_estimate_pdf(pdf_file, amount_eur=amt, est_date="2026-11-17", zone_text="portiere avant gauche")
            claim = {
                "claim_id": cid,
                "policy_id": pol_cov,
                "declared_at": "2026-12-12T10:00:00Z",
                "incident": {"date": "2026-11-15", "type": "collision", "description": "Major severe lateral left crash."},
                "estimated_amount_eur": int(amt * mult * 2.0),
                "attachments": [f"assets/{img_file.name}", f"assets/{pdf_file.name}"],
            }
            label = {"coverage_decision": "undetermined", "route": "fraud_review", "is_fraud": 1}

        else:  # latent_staged_fraud -> paper-consistent staged impact (True False Negative limitation!)
            amt = rng.randint(1500, 2700)
            form_amt = int(amt * rng.uniform(1.02, 1.18))
            _draw_car_image(img_file, severity="moderate", seed=i, exif_datetime="2026:11:18 17:30:00")
            _write_estimate_pdf(pdf_file, amount_eur=amt, est_date="2026-11-20", zone_text="portiere avant gauche")
            claim = {
                "claim_id": cid,
                "policy_id": pol_cov,
                "declared_at": _sample_declared_at(rng, 18),
                "incident": {"date": "2026-11-18", "type": "collision", "description": "Choc lateral gauche en stationnement."},
                "estimated_amount_eur": form_amt,
                "attachments": [f"assets/{img_file.name}", f"assets/{pdf_file.name}"],
            }
            label = {"coverage_decision": "undetermined", "route": "fraud_review", "is_fraud": 1}

        records.append({"split": split, "scenario": scen, "claim": claim, "label": label})

    anchor_pdf = assets_dir / "CLM-BM-ANCHOR-estimate.pdf"
    _write_estimate_pdf(anchor_pdf, amount_eur=2000, est_date="2026-11-03", zone_text="portiere avant gauche")
    anchor = {
        "split": "anchor",
        "scenario": "clean_covered",
        "claim": {
            "claim_id": "CLM-BM-000",
            "policy_id": "POL-BM-FULL",
            "incident": {"date": "2026-11-02", "type": "collision", "description": "Choc lateral gauche."},
            "estimated_amount_eur": 2000,
            "attachments": [f"assets/{shared_dup_img.name}", f"assets/{anchor_pdf.name}"],
        },
        "label": {"coverage_decision": "covered", "route": "automatic", "is_fraud": 0},
    }

    dataset = {"seed": seed, "anchor": anchor, "records": records}
    out_file = BENCH_DIR / "vericlaim_400.json"
    out_file.write_text(json.dumps(dataset, indent=2), encoding="utf-8")
    return dataset


if __name__ == "__main__":
    ds = generate_benchmark()
    print(f"Generated {len(ds['records'])} benchmark claims in {BENCH_DIR}")
