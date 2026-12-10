# VeriClaim Vision Weights (`models/`)

2-Stage Vision Pipeline loaded automatically offline on CPU by `vericlaim/agents/image_agent.py`:

1. **Stage 1 — Vehicle Presence Gate:** `yolo26n_coco_gate.pt` (`5.3 MB`, COCO 80-class detector). Verifies that a real vehicle (`car`, `truck`, `bus`, `motorcycle`) is present before damage segmentation, rejecting off-topic photos (animals, objects, documents) to `human_review` (`Clause C-03`, `0 EUR`).
2. **Stage 2 — Damage Instance Segmentation:** `yolo26n_vehide_seg.pt` (`6.27 MB`, fine-tuned via `scripts/train_vehide_kaggle.ipynb` on Kaggle Tesla T4 GPU on **VehiDE**, Apache 2.0). Computes exact non-overlapping pixel mask union across 7 vehicle damage classes (`Box mAP@50 = 0.418`, `Mask mAP@50 = 0.385`, `broken_glass = 0.743`).
3. `vehide_metrics.json` (measured validation metrics on 2,322 VehiDE images / 6,030 masks, read by `scripts/generate_report.py` and `/api/eval-metrics`).

Never commit raw VehiDE dataset images to Git.
