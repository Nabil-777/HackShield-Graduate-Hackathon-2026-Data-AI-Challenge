"""Regression checks for extraction from French repair estimate PDFs."""

import json

import pymupdf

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
    assert summarize(rows)["zones_micro"]["f1"] >= 0.85


def test_scanned_demo_estimate_extracts_all_fields() -> None:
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
