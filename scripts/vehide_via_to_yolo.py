"""Convert VehiDE VIA JSON annotations (0Train_via_annos.json / 0Val_via_annos.json) to YOLOv8n-seg format.

Handles native VehiDE Vietnamese & English damage class names (mop_lom, tray_son, rach, vo_kinh,
be_den, thung, mat_bo_phan).
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from PIL import Image

VEHIDE_CLASSES = [
    "dent",
    "scratch",
    "crack",
    "broken_glass",
    "broken_lamp",
    "broken_part",
    "missing_part",
    "other_damage",
]
CLASS_TO_ID = {name: idx for idx, name in enumerate(VEHIDE_CLASSES)}

NATIVE_TO_CANONICAL = {
    "mop_lom": "dent",
    "dent": "dent",
    "dents": "dent",
    "tray_son": "scratch",
    "scratch": "scratch",
    "scratches": "scratch",
    "rach": "crack",
    "nut": "crack",
    "crack": "crack",
    "vo_kinh": "broken_glass",
    "shattered_glass": "broken_glass",
    "broken_glass": "broken_glass",
    "glass": "broken_glass",
    "be_den": "broken_lamp",
    "broken_lamp": "broken_lamp",
    "lamp": "broken_lamp",
    "thung": "broken_part",
    "puncture": "broken_part",
    "broken_part": "broken_part",
    "mat_bo_phan": "missing_part",
    "missing_part": "missing_part",
}


def _map_class(raw_label: str) -> int:
    norm = (raw_label or "").strip().lower().replace(" ", "_").replace("-", "_")
    if norm in NATIVE_TO_CANONICAL:
        return CLASS_TO_ID[NATIVE_TO_CANONICAL[norm]]
    for key, target in NATIVE_TO_CANONICAL.items():
        if key in norm:
            return CLASS_TO_ID[target]
    return CLASS_TO_ID["other_damage"]


def convert_via_split(via_json: Path, images_dir: Path, out_images: Path, out_labels: Path) -> int:
    out_images.mkdir(parents=True, exist_ok=True)
    out_labels.mkdir(parents=True, exist_ok=True)
    annotations = json.loads(via_json.read_text(encoding="utf-8"))
    records = annotations.values() if isinstance(annotations, dict) else annotations

    converted = 0
    for rec in records:
        if not isinstance(rec, dict):
            continue
        fname = rec.get("filename") or rec.get("name")
        if not fname:
            continue
        src_img = images_dir / fname
        if not src_img.exists():
            continue
        with Image.open(src_img) as im:
            w, h = im.size
        regions = rec.get("regions") or []
        if isinstance(regions, dict):
            regions = list(regions.values())

        lines: list[str] = []
        for reg in regions:
            shape = reg.get("shape_attributes", reg)
            attrs = reg.get("region_attributes", {})
            xs = reg.get("all_x") or shape.get("all_points_x") or []
            ys = reg.get("all_y") or shape.get("all_points_y") or []
            if len(xs) < 3 or len(xs) != len(ys):
                continue
            raw_cls = (
                reg.get("class")
                or attrs.get("class")
                or attrs.get("name")
                or attrs.get("damage")
                or attrs.get("type")
                or ""
            )
            if isinstance(raw_cls, dict):
                raw_cls = next((k for k, v in raw_cls.items() if v), "")
            cls_id = _map_class(str(raw_cls))
            coords = []
            for x, y in zip(xs, ys):
                coords.append(f"{min(1.0, max(0.0, float(x) / w)):.5f}")
                coords.append(f"{min(1.0, max(0.0, float(y) / h)):.5f}")
            lines.append(f"{cls_id} " + " ".join(coords))

        dst_img = out_images / src_img.name
        if not dst_img.exists():
            shutil.copy2(src_img, dst_img)
        (out_labels / f"{src_img.stem}.txt").write_text("\n".join(lines), encoding="utf-8")
        converted += 1
    return converted


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert VehiDE VIA JSON to YOLOv8n-seg & optionally train")
    parser.add_argument("--vehide-dir", type=Path, default=Path("data/vehide"))
    parser.add_argument("--out-dir", type=Path, default=Path("data/vehide_yolo"))
    parser.add_argument("--epochs", type=int, default=25)
    parser.add_argument("--train", action="store_true")
    args = parser.parse_args()

    img_dir = args.vehide_dir / "image"
    n_train = convert_via_split(
        args.vehide_dir / "0Train_via_annos.json",
        img_dir,
        args.out_dir / "images" / "train",
        args.out_dir / "labels" / "train",
    )
    n_val = convert_via_split(
        args.vehide_dir / "0Val_via_annos.json",
        img_dir,
        args.out_dir / "images" / "val",
        args.out_dir / "labels" / "val",
    )
    yaml_path = args.out_dir / "vehide.yaml"
    yaml_content = (
        f"path: {args.out_dir.resolve()}\n"
        "train: images/train\n"
        "val: images/val\n"
        "names:\n" + "\n".join(f"  {i}: {name}" for i, name in enumerate(VEHIDE_CLASSES)) + "\n"
    )
    yaml_path.write_text(yaml_content, encoding="utf-8")
    print(f"Converted VehiDE -> {n_train} train, {n_val} val images. Config: {yaml_path}")

    if args.train:
        from ultralytics import YOLO

        model = YOLO("yolov8n-seg.pt")
        model.train(data=str(yaml_path), epochs=args.epochs, imgsz=640, batch=16, project="runs/vehide")


if __name__ == "__main__":
    main()
