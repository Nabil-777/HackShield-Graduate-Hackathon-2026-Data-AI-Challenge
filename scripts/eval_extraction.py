"""Evaluate document evidence against manually mapped synthetic PDF labels."""

from __future__ import annotations

import json
from pathlib import Path

from vericlaim.agents.document_agent import run_document_agent
from vericlaim.schemas import AttachmentKind, CanonicalAttachment

ROOT = Path(__file__).resolve().parents[1]
BENCHMARK = ROOT / "data/extraction-benchmark"
OUTPUT = ROOT / "results/eval/extraction.json"
FIELDS = {
    "amount_eur": "ev-pdf-estimate-amount",
    "estimate_date": "ev-pdf-estimate-date",
    "zones": "ev-pdf-repair-zone",
}
METHODS = {"text": "pymupdf_text", "scanned": "rapidocr"}


def evaluate_document(label: dict, directory: Path = BENCHMARK) -> dict:
    path = directory / label["file"]
    attachment = CanonicalAttachment(
        raw_path=path.name,
        resolved_path=str(path),
        declared_kind=AttachmentKind.PDF,
        detected_mime="application/pdf",
        exists=path.is_file(),
        size_bytes=path.stat().st_size if path.is_file() else 0,
    )
    evidence, errors = run_document_agent([attachment])
    attributes = {item.evidence_id: item.attributes for item in evidence}
    actual = {field: attributes.get(evidence_id, {}).get(field) for field, evidence_id in FIELDS.items()}
    actual["zones"] = sorted(set(actual["zones"] or []))
    methods = sorted({item.attributes["extraction_method"] for item in evidence if "extraction_method" in item.attributes})
    expected_zones = set(label["zones"])
    actual_zones = set(actual["zones"])
    matches = {
        "amount_eur": actual["amount_eur"] is not None
        and abs(actual["amount_eur"] - label["amount_eur"]) <= 0.01 + 1e-9,
        "estimate_date": actual["estimate_date"] == label["estimate_date"],
        "zones": actual_zones == expected_zones,
    }
    issues = [
        {
            "field": field,
            "reason": "missing" if actual[field] is None or actual[field] == [] else "mismatch",
            "expected": label[field],
            "actual": actual[field],
        }
        for field, matches_expected in matches.items()
        if not matches_expected
    ]
    expected_method = METHODS[label["kind"]]
    if methods != [expected_method]:
        issues.append(
            {"field": "extraction_method", "reason": "unexpected method", "expected": expected_method, "actual": methods}
        )
    return {
        "file": label["file"],
        "kind": label["kind"],
        "extraction_methods": methods,
        "agent_errors": [error.value for error in errors],
        "issues": issues,
        "matches": matches,
        "zone_counts": {
            "tp": len(expected_zones & actual_zones),
            "fp": len(actual_zones - expected_zones),
            "fn": len(expected_zones - actual_zones),
        },
    }


def summarize(rows: list[dict]) -> dict:
    count = len(rows)
    tp, fp, fn = (sum(row["zone_counts"][key] for row in rows) for key in ("tp", "fp", "fn"))
    return {
        "documents": count,
        "exact_match": {
            **{field: sum(row["matches"][field] for row in rows) / count for field in FIELDS},
            "all_fields": sum(all(row["matches"].values()) for row in rows) / count,
        },
        "zones_micro": {
            "precision": tp / (tp + fp) if tp + fp else 0.0,
            "recall": tp / (tp + fn) if tp + fn else 0.0,
            "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else 0.0,
            "tp": tp,
            "fp": fp,
            "fn": fn,
        },
    }


def main() -> None:
    labels = json.loads((BENCHMARK / "labels.json").read_text(encoding="utf-8"))
    rows = [evaluate_document(label) for label in labels]
    report = {
        "overall": summarize(rows),
        **{kind: summarize([row for row in rows if row["kind"] == kind]) for kind in METHODS},
        "failures": [
            {key: row[key] for key in ("file", "kind", "extraction_methods", "agent_errors", "issues")}
            for row in rows
            if row["issues"] or row["agent_errors"]
        ],
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for group in ("overall", *METHODS):
        print(group, report[group])
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
