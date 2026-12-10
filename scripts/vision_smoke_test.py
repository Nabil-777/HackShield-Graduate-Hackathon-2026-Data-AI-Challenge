"""Run the real image agent (YOLO26n-seg backend) on a folder of VehiDE validation photos.

The photos are NOT stored in the repo (VehiDE images must not be committed). Usage:
    python scripts/vision_smoke_test.py --samples <dir with photos + ground_truth.json>

This is a qualitative sanity check on a handful of photos, not a benchmark: the quantitative
evaluation is models/vehide_metrics.json (2,322 validation images).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vericlaim.agents.image_agent import run_image_agent
from vericlaim.orchestrator import DEFAULT_YOLO_WEIGHTS
from vericlaim.schemas import AttachmentKind, CanonicalAttachment

NATIVE_TO_CANONICAL = {
    "mop_lom": "dent", "tray_son": "scratch", "rach": "crack", "vo_kinh": "broken_glass",
    "be_den": "broken_lamp", "thung": "broken_part", "mat_bo_phan": "missing_part",
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", type=Path, required=True)
    args = ap.parse_args()

    gt = json.loads((args.samples / "ground_truth.json").read_text())
    rows, hits, gt_total, pred_total = [], 0, 0, 0
    for item in gt:
        path = args.samples / item["file"]
        att = CanonicalAttachment(
            raw_path=item["file"], resolved_path=str(path), declared_kind=AttachmentKind.IMAGE,
            exists=True, size_bytes=path.stat().st_size,
        )
        t0 = time.perf_counter()
        evs, errs = run_image_agent("SMOKE", [att], known_phashes={}, yolo_weights_path=DEFAULT_YOLO_WEIGHTS, vision_backend="yolo")
        ms = (time.perf_counter() - t0) * 1000
        a = evs[0].attributes
        expected = {NATIVE_TO_CANONICAL[c] for c in item["gt_classes"]}
        predicted = set(a.get("damage_classes", []))
        hits += len(expected & predicted)
        gt_total += len(expected)
        pred_total += len(predicted)
        rows.append((item["file"][:28], sorted(expected), sorted(predicted), a.get("severity"), a.get("extraction_mode"), a.get("vision_fallback_reason"), round(ms)))

    for r in rows:
        print(f"{r[0]:<30} GT={r[1]} | PRED={r[2]} | sev={r[3]} | mode={r[4]} | fallback={r[5]} | {r[6]} ms")
    print(f"\nClass-level recall on {len(rows)} photos: {hits}/{gt_total}   predicted classes: {pred_total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
