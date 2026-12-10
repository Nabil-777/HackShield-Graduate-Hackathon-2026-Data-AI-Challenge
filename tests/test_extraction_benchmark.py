"""Regression checks for extraction from French repair estimate PDFs."""

import json

import pymupdf
import pytest

from vericlaim.agents.document_agent import _ZONE_LINE_RE, _parse_amount
from vericlaim.ontology import extract_zones

from scripts.eval_extraction import BENCHMARK, evaluate_document, summarize


def test_text_estimate_benchmark() -> None:
    labels = json.loads((BENCHMARK / "labels.json").read_text(encoding="utf-8"))
    pdfs = {path.name for path in BENCHMARK.glob("*.pdf")}
    assert len(labels) == len(pdfs) == 30
    assert {label["file"] for label in labels} == pdfs
    assert sum(path.stat().st_size for path in BENCHMARK.iterdir()) < 3_000_000

    rows = [evaluate_document(label) for label in labels if label["kind"] == "text"]
    assert len(rows) == 25
    assert all(row["extraction_methods"] == ["pymupdf_text"] for row in rows)
    assert all(row["matches"]["amount_eur"] for row in rows)
    assert all(row["matches"]["estimate_date"] for row in rows)
    assert summarize(rows)["zones_micro"]["f1"] >= 0.80


def test_scanned_demo_estimate_extracts_all_fields() -> None:
    pytest.importorskip("rapidocr_onnxruntime")
    labels = json.loads((BENCHMARK / "labels.json").read_text(encoding="utf-8"))
    scans = [label for label in labels if label["kind"] == "scanned"]
    assert len(scans) == 5
    for label in scans:
        with pymupdf.open(BENCHMARK / label["file"]) as document:
            assert all(not page.get_text().strip() for page in document)

    row = evaluate_document(next(label for label in scans if label["file"] == "devis-06.pdf"))
    assert row["extraction_methods"] == ["rapidocr"]
    assert row["issues"] == []
    assert row["agent_errors"] == []

    # All 5 scanned PDFs must extract amount_eur and estimate_date accurately (even when OCR drops trailing €)
    scan_rows = [evaluate_document(label) for label in scans]
    assert all(r["extraction_methods"] == ["rapidocr"] for r in scan_rows)
    assert all(r["matches"]["amount_eur"] for r in scan_rows)
    assert all(r["matches"]["estimate_date"] for r in scan_rows)
    assert summarize(scan_rows)["zones_micro"]["f1"] >= 0.85


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("1.550,00", 1550.0), ("12.345,67", 12345.67), ("1.550", 1550.0), ("1,550.00", 1550.0),
     ("2 400,00", 2400.0), ("1850", 1850.0), ("1550,5", 1550.5)],
)
def test_parse_amount_thousands_and_decimals(raw: str, expected: float) -> None:
    assert _parse_amount(raw) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Devis de réparation n° 123\nRemplacement du pare-chocs avant", {"front_bumper"}),
        ("Réparation du pare-brise\nRemplacement du pare-chocs arrière", {"rear", "windshield"}),
        ("Garantie réparation 12 mois\nPare-chocs avant", {"front_bumper"}),
        ("DEVIS DE REPARATION\nReference: DEV-1\nZone : pare-brise", {"windshield"}),
    ],
)
def test_zone_line_does_not_hide_other_zones(text: str, expected: set[str]) -> None:
    match = _ZONE_LINE_RE.search(text)
    zones = extract_zones(match.group(1)) if match else []
    if not zones:
        zones = extract_zones(text)
    assert {z.value for z in zones} == expected
