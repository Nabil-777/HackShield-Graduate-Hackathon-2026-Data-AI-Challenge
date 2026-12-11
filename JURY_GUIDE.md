# Jury Evaluation Guide — VeriClaim (Team `thing` · `BRANCH_thing`)

This 1-page guide lets an AXA evaluator verify every requirement of [`EVALUATION.md`](EVALUATION.md), [`EVALUATOR_GUIDE.md`](EVALUATOR_GUIDE.md), and [`SUBMISSION.md`](SUBMISSION.md) in **under 3 minutes**, 100% offline on CPU (0 API key required).

---

## 1. One-Command Automated Audit (7 Gates + Full Test Suite)

```bash
# Linux / macOS
make install && make verify

# Windows PowerShell
.\run.ps1 install; .\run.ps1 verify
```

**Verified in GitHub Actions CI (clean Ubuntu Python 3.12 runner):**
[![VeriClaim CI](https://github.com/Nabil-777/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge/actions/workflows/ci.yml/badge.svg?branch=BRANCH_thing)](https://github.com/Nabil-777/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge/actions/workflows/ci.yml)

`python scripts/verify_all.py` checks 7 release gates automatically:
1. **Official starter cases (5/5 PASS):** `CLM-DEMO-001` + `CLM-SYN-001..004`
2. **Full `pytest` suite:** unit, Blind Arbiter, Citation Validator, 2-Stage Vision (COCO Gate + VehiDE `YOLO26n-seg`), offline `RapidOCR` scan, PDF extraction benchmark, agent crash isolation + parallel execution, counterfactuals, 3×3 sensitivity, and live FastAPI endpoints
3. **JSON Schema contract:** 5/5 official `EvidenceStore` files validated against `contracts/evidence-store.schema.json`
4. **Frozen evaluation artifacts:** `results/eval/metrics.json`, `sensitivity.json`, `extraction.json`, `fraud_score_distribution.json`, and 6 plots
5. **VehiDE trained weights:** `models/yolo26n_vehide_seg.pt` (`6.27 MB`) + `models/yolo26n_coco_gate.pt` (`5.3 MB`) + `models/vehide_metrics.json`
6. **5-page PDF technical report:** `report/VeriClaim_HackShield_E2_Report.pdf` (0 placeholders)
7. **Security & hygiene:** 0 secrets, 0 `.env`, 0 raw VehiDE photos committed

---

## 2. Criterion-by-Criterion Proof Map (`EVALUATION.md` — 100 pts)

| Criterion (pts) | Key Proof in `BRANCH_thing` | Where to Inspect |
|---|---|---|
| **Working prototype (25)** | Offline CPU pipeline, parallel modal agents with `safe_run()` crash isolation, Linux/macOS/Windows | `vericlaim/orchestrator.py`, `vericlaim/agents/base.py`, CI badge above |
| **Multimodal (20)** | Form + Policy + **2-Stage Vision** (`yolo26n_coco_gate.pt` off-topic gate + Kaggle-trained `yolo26n_vehide_seg.pt`) + PDF/TXT & **offline RapidOCR** | `vericlaim/agents/image_agent.py`, `document_agent.py`, `models/vehide_metrics.json` |
| **Fraud & decision (15)** | 8 explainable Noisy-OR signals, deterministic priority tree (`C-01..C-05`), never auto-declines on fraud suspicion | `vericlaim/consistency.py`, `vericlaim/fraud.py`, `vericlaim/arbiter.py` |
| **Measurement rigor (15)** | Frozen `N=300` hidden test (`90.33%` acc, IC 95% `[87.0–93.7%]`, Fraud F1 `0.841`), `OOD-25` (`0.600`), 30-PDF extraction benchmark, 3×3 sensitivity sweep, fraud score histogram, unavailability tests | `results/eval/`, `report/VeriClaim_HackShield_E2_Report.pdf` |
| **Traceability (10)** | Blind Arbiter proven (`test_blind_arbiter.py` deletes raw files before arbitration), **100% valid citations** (`50/50` injected faults blocked), live **Boundary-2 Counterfactuals** (`<1 ms`) | `vericlaim/rag/citation_validator.py`, `vericlaim/counterfactual.py`, `tests/test_blind_arbiter.py` |
| **Code & docs (10)** | Modular Ports & Adapters (`vericlaim/`), pinned `requirements-lock.txt`, `README.md`, 5-page PDF report, 7-slide deck | `report/VeriClaim_HackShield_E2_Report.pdf`, `report/VeriClaim_HackShield_E2_Slides.pdf` |
| **Presentation & demo (5)** | Interactive 4-view WebApp (`make ui` → `http://localhost:8000`) showing evidence, decision, fraud waterfall, counterfactuals, next steps, and known limits on one screen | `api/main.py`, `web/`, `report/VeriClaim_Slides.html` |

---

## 3. Two-Minute Live Demo Walkthrough (`make ui` → `http://localhost:8000`)

1. **Official Normal & Fraud Cases (`Analyseur de sinistres`):** Inspect `CLM-SYN-001` (`COUVERT · 1 550 €`) and `CLM-SYN-003` (`REVUE FRAUDE · C-04 · 0 €`), click any citation pill to highlight its row in `EvidenceStore`, and inspect **Analyse contrefactuelle** + **Que faire maintenant ?** + **Limites connues**.
2. **Stress-Test Panel (`Simuler une panne`):** Toggle *Simuler hallucination LLM* on `CLM-SYN-001` to watch `ev-invented-999` rejected live (**100% valid citations**).
3. **Custom Real-Photo / Scanned-PDF Upload (`Déposer un dossier`):**
   - Drop a repair estimate PDF (even an image-only scan) + damaged car photo → auto-fills form via `POST /api/extract-preview` (`PyMuPDF` / `RapidOCR`) and displays the **live `YOLO26n-seg` segmentation mask overlay** (with Original / Mask toggle).
   - Change the claim ID (`CLM-TEST-001` → `CLM-TEST-002`) and resubmit the exact same photo → live session pHash memory catches **`duplicate_image_phash` (`REVUE FRAUDE · C-04`)** + flags reused estimate SHA-256!
   - Drop an off-topic photo (e.g., cat or coffee cup) → Stage-1 COCO Vehicle Gate draws the rejection box and blocks it cleanly to `REVUE HUMAINE (C-03 · 0 €)`.
   - Select `POL-UNKNOWN-999` → triggers `Priority 1` missing-policy escalation (`C-03`), and log reviewer decisions via the persisted audit trail (`Exporter Audit .jsonl`).
4. **Metrics & Report (`Évaluation & Métriques`):** Inspect ablations, VehiDE per-class AP@50, 3×3 sensitivity table, and download the 5-page PDF report directly.
