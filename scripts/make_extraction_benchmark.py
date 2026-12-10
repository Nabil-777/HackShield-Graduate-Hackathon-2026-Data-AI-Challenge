"""Generate fictional French repair estimates and independent field labels."""

from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path
from shutil import copyfile

import pymupdf as fitz

ROOT = Path(__file__).resolve().parents[1]
BENCHMARK = ROOT / "data/extraction-benchmark"
SAMPLES = ROOT / "data/sample-claim"

# Manual mappings to VeriClaim's supported zones. The hood has no dedicated zone.
REPAIRS = (
    ("Remplacement du pare-chocs avant", "front_bumper"),
    ("Redressage de la portière arrière gauche", "rear"),
    ("Remplacement du pare-brise", "windshield"),
    ("Redressage du capot", None),
    ("Remplacement du support moteur", "engine"),
    ("Peinture de l’aile avant gauche", "front_left"),
    ("Redressage de l’aile avant droite", "front_right"),
)
GARAGES = (
    ("Garage Atlas des Brumes", "12 rue des Écrous Bleus"),
    ("Atelier du Pignon Lunaire", "8 allée des Tôles Vertes"),
    ("Carrosserie des Rivets d'Or", "27 impasse des Clés Levantes"),
)
SCANS = {6, 12, 18, 24, 30}


def euros(cents: int) -> str:
    return f"{cents // 100:,}".replace(",", " ") + f",{cents % 100:02d}"


def make_quote(path: Path, number: int, rng: random.Random) -> dict:
    scanned = number in SCANS
    layout = (number // 6 - 1 if scanned else number - 1) % len(GARAGES)
    garage, address = GARAGES[layout]
    issued = date(2026, 1, 1) + timedelta(days=rng.randrange(330))
    repair_ids = [0] if number in {1, 6} else rng.sample(range(len(REPAIRS)), 1 + (number % 4 == 0))
    repairs = [REPAIRS[i] for i in repair_ids]
    operations = [label for label, _ in repairs] + ["Main-d’œuvre atelier", "Consommables et protection"]
    prices = [rng.randrange(150, 1000) * 100 for _ in repairs] + [25000, 4500]
    if number == 1:
        prices = [170500, 25000, 4500]
    if number == 6:
        prices = [99500, 25000, 4500]
    subtotal = sum(prices)
    tax = subtotal // 5
    total = subtotal + tax
    amount_text = f"{euros(total)} €"
    if number % 5 == 0 or number == 6:
        amount_text = f"{total // 100} EUR" if total % 100 == 0 else f"{total / 100:.2f} EUR"

    accent = ((0.08, 0.24, 0.38), (0.15, 0.32, 0.25), (0.34, 0.22, 0.16))[layout]
    with fitz.open() as document:
        page = document.new_page()
        page.insert_font(fontname="QuoteBold", fontbuffer=fitz.Font("hebo").buffer)
        page.insert_font(fontname="QuoteRegular", fontbuffer=fitz.Font("helv").buffer)
        page.draw_rect(fitz.Rect(40, 42, 555, 111), color=accent, fill=accent)
        page.insert_text((54, 72), garage, fontsize=22, fontname="QuoteBold", color=(1, 1, 1))
        page.insert_text((54, 94), f"{address}, Val-des-Brumes", fontsize=12, color=(1, 1, 1))
        page.insert_text((45, 149), "DEVIS DE RÉPARATION", fontsize=22, fontname="QuoteBold", color=accent)
        page.insert_text((45, 177), f"Référence : DV-2026-{number:04d}", fontsize=13)
        date_text = issued.isoformat() if number % 2 == 0 else issued.strftime("%d/%m/%Y")
        date_label = "Date" if layout == 1 else "Date du devis"
        page.insert_text((45, 201), f"{date_label} : {date_text}", fontsize=15)
        page.insert_text((45, 226), "Dossier véhicule : série atelier (identifiant fictif)", fontsize=11)

        page.draw_rect(fitz.Rect(40, 260, 555, 288), color=accent, fill=accent)
        for x, heading in ((51, "Désignation"), (393, "Qté"), (459, "Montant HT")):
            page.insert_text((x, 279), heading, fontsize=12, fontname="QuoteBold", color=(1, 1, 1))
        for row, (operation, price) in enumerate(zip(operations, prices, strict=True)):
            y = 313 + row * 31
            if row % 2 == 0 and layout != 1:
                page.draw_rect(fitz.Rect(40, y - 19, 555, y + 8), color=None, fill=(0.93, 0.95, 0.96))
            page.insert_text((51, y), operation, fontsize=14, fontname="QuoteRegular")
            page.insert_text((402, y), "1", fontsize=12)
            page.insert_text((459, y), euros(price), fontsize=12)

        subtotal_label = "Sous-total" if layout == 1 else "Total HT"
        x = 51 if layout == 2 else 340
        page.insert_text((x, 465), f"{subtotal_label} : {euros(subtotal)} EUR", fontsize=13)
        page.insert_text((x, 490), f"TVA (20 %) : {euros(tax)} EUR", fontsize=13)
        total_label = "Montant total TTC" if layout == 2 else "Total TTC"
        page.insert_text((x, 523), f"{total_label} : {amount_text}", fontsize=15, fontname="QuoteBold", color=accent)
        page.draw_line((40, 567), (555, 567), color=accent)
        page.insert_text((45, 590), "Offre valable 30 jours. Travaux soumis à l’accord du client.", fontsize=11, fontname="QuoteRegular")
        page.insert_text((45, 609), "Document fictif destiné à la démonstration.", fontsize=10)

        if scanned:
            bitmap = page.get_pixmap(dpi=165, colorspace=fitz.csGRAY)
            with fitz.open() as image_document:
                image_page = image_document.new_page(width=page.rect.width, height=page.rect.height)
                image_page.insert_image(image_page.rect, stream=bitmap.tobytes("png"))
                image_document.save(str(path), deflate=True, no_new_id=True)
        else:
            document.subset_fonts()
            document.save(str(path), deflate=True, no_new_id=True)

    return {
        "file": path.name,
        "kind": "scanned" if scanned else "text",
        "amount_eur": total / 100,
        "estimate_date": issued.isoformat(),
        "zones": sorted({zone for _, zone in repairs if zone is not None}),
    }


def main() -> None:
    BENCHMARK.mkdir(parents=True, exist_ok=True)
    SAMPLES.mkdir(parents=True, exist_ok=True)
    rng = random.Random(2026)
    labels = [make_quote(BENCHMARK / f"devis-{i:02d}.pdf", i, rng) for i in range(1, 31)]
    (BENCHMARK / "labels.json").write_text(
        json.dumps(labels, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    copyfile(BENCHMARK / "devis-01.pdf", SAMPLES / "devis-garage-atlas.pdf")
    copyfile(BENCHMARK / "devis-06.pdf", SAMPLES / "devis-scanne.pdf")


if __name__ == "__main__":
    main()
