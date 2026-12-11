# VeriClaim — Team `thing` (`BRANCH_thing`)

[![VeriClaim CI (7-Gate Verification)](https://github.com/Nabil-777/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge/actions/workflows/ci.yml/badge.svg?branch=BRANCH_thing)](https://github.com/Nabil-777/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge/actions/workflows/ci.yml)

> **HackShield Graduate Hackathon 2026 E2 (Data & AI Challenge)** — **Equipe `thing`** (Nabil Baghoughi · Mohamed Ouzerzou)
> **Guide Jury (3 min) :** [`JURY_GUIDE.md`](JURY_GUIDE.md) · **Rapport PDF (5p) :** [`report/VeriClaim_HackShield_E2_Report.pdf`](report/VeriClaim_HackShield_E2_Report.pdf) · **Slides (7p 16:9) :** [`report/VeriClaim_HackShield_E2_Slides.pdf`](report/VeriClaim_HackShield_E2_Slides.pdf) · **100 % Offline CPU**

### Resultats en 30 secondes (verifiables via `make verify`)

| Critere | Resultat mesure | Source / Commande |
|---|---|---|
| **Cas officiels AXA (5/5)** | **100 % PASS** (`CLM-DEMO-001` + `CLM-SYN-001..004`) | `make demo` · `results/official/` |
| **Hidden Test gele (`N=300`, Noisy-OR)** | **Decision Acc 90.33 %** (IC 95 % `[87.0 %, 93.7 %]`) · **Macro-F1 0.918** | `results/eval/metrics.json` |
| **Detection de fraude (`N=300`, 64 pos.)** | **Fraud F1 0.841** (`P=0.784`, `R=0.906`, `ROC-AUC=0.925`) | `results/eval/metrics.json` |
| **Traçabilite & Anti-Hallucination** | **100 % citations valides** · **0 erreur JSON Schema** · Arbitre Aveugle + Contrefactuels | `make test` (65 tests `pytest` : OCR, YOLO, audio, securite, pHash, audit, UI 9 pages) |
| **Vision 2-Etages (VehiDE + COCO Gate)** | Stage-1 `yolo26n_coco_gate.pt` (rejet hors-sujet) + Stage-2 `yolo26n_vehide_seg.pt` (`Box mAP@50=0.418`, `broken_glass=0.743`) | `models/vehide_metrics.json` |
| **Suite adversariale `OOD-25`** | **84.0 %** accuracy · **0.600** Fraud F1 (limites documentees dans le rapport) | `results/eval/metrics.json` |
| **Sensibilite (±25 % poids / ±0.05 seuil)** | **0/300** bascules (74/74 `fraud_review` regis par regles Priorite 2 ; score Noisy-OR `0.54→0.67→0.78` classe et priorise la file SIU) | `results/eval/sensitivity.json` |

```bash
# Installation + Verification complete (7 gates) + WebApp interactive (http://localhost:8000)
make install && make verify && make ui       # Linux / macOS
.\run.ps1 install; .\run.ps1 verify; .\run.ps1 ui   # Windows PowerShell
```

---

## Kit de depart AXA (Reference)

VeriClaim est un prototype de tri et d'arbitrage de sinistres d'assurance. Le systeme recoit un dossier de sinistre automobile et produit une decision traceable, un score de risque de fraude et un projet de lettre.

Ce depot est le kit de depart des equipes. Il contient le sujet, le perimetre recommande, les contrats d'echange, un dossier de demonstration et la grille d'evaluation.

## Demarrage rapide

1. Lire [BRIEF.md](BRIEF.md), puis choisir un niveau d'ambition.
2. Prendre connaissance du contrat [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json).
3. Executer la chaine sur [data/sample-claim](data/sample-claim/).
4. Mesurer le resultat avec [EVALUATION.md](EVALUATION.md).
5. Pour noter les equipes, suivre [EVALUATOR_GUIDE.md](EVALUATOR_GUIDE.md).
6. Completer [SUBMISSION.md](SUBMISSION.md) avant la soutenance.
7. Pour le workflow des branches et les acces directs, suivre [COLLABORATION.md](COLLABORATION.md).
8. Pour les resultats et metriques a fournir, suivre [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md).

## Travail demande aux equipes

Construire un prototype qui transforme un dossier de sinistre automobile en decision exploitable et verifiable.

Le prototype doit au minimum :

- recevoir et valider un dossier de sinistre ;
- analyser au moins deux modalites, par exemple formulaire + image ou formulaire + document ;
- produire des conclusions structurees dans l'EvidenceStore ;
- rechercher les clauses pertinentes du contrat et citer les preuves utilisees ;
- calculer un score de risque de fraude avec des signaux explicables ;
- prendre une decision ou orienter le dossier vers une revue humaine ;
- gerer au moins un fichier manquant, une information contradictoire ou une sortie invalide ;
- fournir une demonstration, des tests et des mesures ;
- documenter les choix techniques, les limites, la latence et le cout estime.

Les equipes peuvent choisir le niveau de base, intermediaire ou avance decrit dans [BRIEF.md](BRIEF.md). Elles doivent privilegier une chaine complete et mesuree plutot qu'une couverture superficielle de toutes les modalites.

## Dataset principal recommande

Le projet recommande **VehiDE** pour l'analyse des dommages automobiles. Il contient environ 13 945 photos haute resolution et plus de 32 000 instances annotees. La page du dataset indique une licence Apache 2.0. Les instructions de telechargement reproductibles sont dans [data/vehide/README.md](data/vehide/README.md).

Les images ne sont pas incluses dans GitHub en raison de leur taille ; chaque equipe les telecharge localement.

Le pack de cas synthetiques inclut aussi des declarations, polices, clauses de contrat et resultats attendus pour tester le flux complet : [data/synthetic-dataset/README.md](data/synthetic-dataset/README.md).



## Principes non negociables

- Les donnees de demonstration sont synthetiques : ne jamais deposer de donnees personnelles reelles.
- L'arbitre ne lit que l'EvidenceStore, jamais les pieces brutes.
- Toute affirmation de decision doit citer un `evidence_id` existant.
- Une sortie invalide doit etre rejetee explicitement et rester observable.
- Les secrets restent dans un fichier `.env` local et ne sont jamais commites.

## Structure

```text
BRIEF.md                 Sujet et objectifs
ARCHITECTURE.md          Architecture cible et flux de demo
DATASETS.md              Donnees autorisees et regles de confidentialite
EVALUATION.md            Mesures et grille de notation
SUBMISSION.md            Checklist de rendu des equipes
EVALUATOR_GUIDE.md       Procedure de notation commune
contracts/               Contrats JSON de l'interface entre agents
data/sample-claim/       Dossier synthetique de demonstration
data/synthetic-dataset/  Cas, polices et contrat synthetiques
data/vehide/             Instructions pour le dataset image principal
```

## Services optionnels

Une implementation locale est acceptable. Les services suivants sont facultatifs : un fournisseur LLM, Supabase pour la persistance et Langfuse pour la tracabilite. Les equipes doivent documenter leurs choix et les limites de leur prototype.

## Licence des donnees

Chaque equipe doit verifier la licence des jeux de donnees externes utilises et l'indiquer dans sa presentation. Le dossier `data/sample-claim` est synthetique et fourni uniquement pour la demonstration.

---

## Prototype Implemente — Installation, Execution & Verification

Cette implementation couvre le niveau **Intermediaire complet + briques Avancees** (Arbitre aveugle verifie par test automatise, Validateur de citations a 2 niveaux, Segmentation `YOLO26n-seg` fine-tunee sur VehiDE, WebApp interactive a 4 vues + API FastAPI, Banc d'evaluation sans biais `VeriClaim-400` avec intervalles de confiance Bootstrap 95 %, et suite adversariale `OOD-25`). Elle fonctionne **100 % hors-ligne sur CPU sans cle API** (avec support optionnel `LiteLLM` via `.env`).

### 1. Installation (Windows PowerShell & Linux / macOS)

Les scripts d'installation configurent `.venv`, installent `torch`/`torchvision` en version **CPU** (evitant 2.5 Go de binaires CUDA inutiles) ainsi que `ultralytics` et toutes les dependances de `requirements.txt` :

**Windows PowerShell :**
```powershell
.\run.ps1 install
```

**Linux / macOS :**
```bash
make install
```

### 2. Commandes principales

| Action | Windows PowerShell | Linux / macOS | CLI Python direct |
| --- | --- | --- | --- |
| Executer les 5 cas officiels (`CLM-DEMO-001` + `CLM-SYN-001..004`) | `.\run.ps1 demo` | `make demo` | `python -m vericlaim demo` |
| Lancer la suite de tests `pytest` (65 tests : officiels + YOLO 2-etages + OCR 5/5 scans + audio FNOL + anti-traversal + pHash + audit + UI 9 pages + API) | `.\run.ps1 test` | `make test` | `pytest -v` |
| Audit automatise complet en 7 gates (code, schema, metriques, PDF, securite) | `.\run.ps1 verify` | `make verify` | `python scripts/verify_all.py` |
| Executer le banc d'evaluation gele (`N=300` hidden test + `OOD-25` + ablations + courbes) | `.\run.ps1 eval` | `make eval` | `python -m vericlaim eval` |
| Ouvrir la WebApp interactive VeriClaim (`http://localhost:8000`) | `.\run.ps1 ui` | `make ui` | `uvicorn api.main:app --port 8000` |
| Lancer l'API REST FastAPI / Swagger (`http://localhost:8000/docs`) | `.\run.ps1 api` | `make api` | `uvicorn api.main:app --reload --port 8000` |

### 3. Architecture & Garanties de Tracabilite

- **Frontiere 1 (`vericlaim/intake.py`, `vericlaim/agents/`)** : seuls l'adaptateur bilingue FR/EN et les specialistes modaux (`form_agent`, `image_agent`, `document_agent`, `policy_loader`) lisent les pieces brutes et ecrivent des preuves conformes a `contracts/evidence-store.schema.json` (`^ev-[a-z0-9-]+$`).
- **Frontiere 2 (`vericlaim/rag/`, `vericlaim/consistency.py`, `vericlaim/fraud.py`, `vericlaim/arbiter.py`)** : le raisonneur contractuel hybride (`BM25` + sous-mots bilingues + fusion `RRF`), l'auditeur de coherence inter-modale, le scoreur de fraude explicable (`Noisy-OR` + `Calibrated Logistic ML` sur signaux reels) et l'**Arbitre Aveugle** ne recoivent **que** l'`EvidenceStore`.
- **Controle anti-hallucination (`vericlaim/rag/citation_validator.py`)** : toute citation inventee est rejetee (`citation_invalid`), regeneree jusqu'a 2 fois, puis basculee sur le redacteur deterministe, garantissant **0 % de citations invalides**.
- **Vision VehiDE (`models/yolo26n_vehide_seg.pt`, `scripts/vehide_via_to_yolo.py`, `scripts/train_vehide_kaggle.ipynb`)** : modele `YOLO26n-seg` (6.27 Mo, Apache 2.0) fine-tune sur `11 621` photos VehiDE (`30 046` masques) et valide sur `2 322` photos (`Box mAP@50 = 0.418`, `broken_glass = 0.743`, `missing_part = 0.586`). Charge automatiquement par `image_agent.py` sur photos reelles (`extraction_mode = "yolo_seg_vehide"`), sans jamais basculer silencieusement (`vision_fallback_reason` explicite). Les dessins synthetiques des benchmarks utilisent explicitement `VERICLAIM_VISION=heuristic`.

### 4. Sorties generees

- `results/example-decision.json` : sortie de reference sur `CLM-SYN-001` conforme a `RESULTS_EXPECTATIONS.md`.
- `results/official/` : `decision.json`, `evidence-store.json`, `trace.json` et `letter.md` pour `CLM-DEMO-001` et `CLM-SYN-001..004`.
- `results/eval/metrics.json` & `results/eval/plots/` : matrices de confusion, courbes Precision-Rappel / seuil de fraude, courbes d'entrainement VehiDE, intervalles Bootstrap 95 %, latences moyenne et `p95`, et table d'ablation.

- `report/VeriClaim_HackShield_E2_Report.pdf` : rapport technique complet en 13 sections (regenerable via `python scripts/generate_report.py`).

Dans `metrics.json`, `agent_reliability` indique les effectifs, les taux par statut et les erreurs par étape sur le test gelé et OOD-25. Sur les quatre dossiers de départ, `unavailability` mesure la part orientée vers une revue humaine ou fraude, la validité des citations et le repli en cas de poids YOLO manquants. Les étapes du Boundary 2 (raisonneur contractuel, auditeur, score de fraude) ne posent pas de statut : leur 100 % `ok` est structurel, pas une fiabilité mesurée. Un agent en échec mène à une revue humaine, sauf si une exclusion contractuelle s'applique déjà (refus automatique motivé).
