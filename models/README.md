# VeriClaim Vision Weights (`models/`)

Trained artifacts produced by `scripts/train_vehide_kaggle.ipynb` (Kaggle Tesla T4 GPU) on **VehiDE** (Apache 2.0):

1. `yolo26n_vehide_seg.pt` (`6.27 MB` — automatically loaded by `vericlaim/agents/image_agent.py` via `ultralytics` + CPU PyTorch)
2. `vehide_metrics.json` (measured validation metrics on 2,322 VehiDE images / 6,030 masks, read by `scripts/generate_report.py` and `/api/eval-metrics`)

Never commit raw VehiDE dataset images to Git.
