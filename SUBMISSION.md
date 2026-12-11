# Checklist de rendu — Equipe `thing` (`BRANCH_thing`)

**Equipe :** `thing` — Nabil Baghoughi (`nabilbaghoughi3@gmail.com`) & Mohamed Ouzerzou (`ouzermed08@gmail.com`)
**Depot GitHub :** `https://github.com/Nabil-777/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge` · **Branche :** `BRANCH_thing`
**Guide Jury 3 min :** [`JURY_GUIDE.md`](JURY_GUIDE.md) · **CI (7 gates) :** [![VeriClaim CI](https://github.com/Nabil-777/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge/actions/workflows/ci.yml/badge.svg?branch=BRANCH_thing)](https://github.com/Nabil-777/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge/actions/workflows/ci.yml)

## A remettre

- [x] **depot lisible avec instructions d'installation ;** — [`README.md`](README.md), [`JURY_GUIDE.md`](JURY_GUIDE.md), [`Makefile`](Makefile), [`run.ps1`](run.ps1), [`requirements-lock.txt`](requirements-lock.txt) (100 % offline CPU : `make install && make verify && make ui`).
- [x] **prototype executable sur au moins un dossier complet ;** — 5/5 cas officiels PASS (`CLM-DEMO-001` + `CLM-SYN-001..004` via `make demo`), sorties archivees dans [`results/official/`](results/official/) + [`results/example-decision.json`](results/example-decision.json).
- [x] **schema ou contrat de l'EvidenceStore ;** — [`contracts/evidence-store.schema.json`](contracts/evidence-store.schema.json) valide strictement par Pydantic v2 ([`vericlaim/schemas.py`](vericlaim/schemas.py)) et `jsonschema` a chaque execution (`0` erreur sur `N=300` + `OOD-25` + 5 cas officiels).
- [x] **au moins une decision avec citations verifiables ;** — Validateur de citations a 2 niveaux ([`vericlaim/rag/citation_validator.py`](vericlaim/rag/citation_validator.py)), **100 % de citations valides**, 50/50 hallucinations injectees rejetees et regenerees.
- [x] **score de fraude et explication des signaux ;** — 8 signaux explicables (`Noisy-OR` + `Calibrated Logistic ML` experimental) dans [`vericlaim/fraud.py`](vericlaim/fraud.py) & [`vericlaim/consistency.py`](vericlaim/consistency.py), waterfall visuel dans la WebApp + analyse contrefactuelle (`<1 ms`) dans [`vericlaim/counterfactual.py`](vericlaim/counterfactual.py).
- [x] **cas d'erreur ou de revue humaine ;** — 7 etats d'erreur explicites (`invalid_input`, `missing_required_document`, `low_quality`, `extraction_failed`, `model_unavailable`, `citation_invalid`, `needs_human_review`), `safe_run()` d'isolation des agents ([`vericlaim/agents/base.py`](vericlaim/agents/base.py)), Stage-1 COCO Vehicle Gate, audio fallback propre, et portail de revue humaine avec audit trail.
- [x] **evaluation avec protocole et chiffres ;** — Jeu de test gele `VeriClaim-400` (`N=300` hidden_test : **90.33 %** acc, IC 95 % `[87.0–93.7 %]`, **Fraud F1 = 0.841**, **ROC-AUC = 0.925**), suite `OOD-25`, benchmark 30 devis PDF FR (dont 5 scans RapidOCR : **100 %** montants & dates), sensibilite 3x3 (`0/300` bascules), indisponibilite agents, et VehiDE `YOLO26n-seg` (`Box mAP@50 = 0.418`, `broken_glass = 0.743`) dans [`results/eval/`](results/eval/).
- [x] **limites, cout, latence et risques ;** — Documentes dans le rapport PDF 5 pages ([`report/VeriClaim_HackShield_E2_Report.pdf`](report/VeriClaim_HackShield_E2_Report.pdf), Section 12), Slide 6 ([`report/VeriClaim_HackShield_E2_Slides.pdf`](report/VeriClaim_HackShield_E2_Slides.pdf)), et affiches en direct dans la carte *"Limites connues du prototype"* de la WebApp.
- [x] **presentation de 5 a 8 minutes ;** — Deck 7 slides 16:9 pret pour la soutenance dans [`report/VeriClaim_HackShield_E2_Slides.pdf`](report/VeriClaim_HackShield_E2_Slides.pdf) (source HTML : [`report/VeriClaim_Slides.html`](report/VeriClaim_Slides.html)).
- [x] **aucune donnee personnelle ni secret dans le depot.** — Verifie automatiquement par la Gate 7 (`scripts/verify_all.py`) et la CI GitHub Actions : `0` secret, `0` `.env`, `0` photo brute VehiDE, `0` PII.

## Format de demonstration

1. **Presenter le dossier entrant** — `CLM-SYN-001` (normal), `CLM-SYN-003` (fraude), `CLM-SYN-002` (piece manquante), ou depot libre (`Déposer un dossier` sur `http://localhost:8000` avec pre-remplissage auto PDF/OCR).
2. **Montrer les sorties des specialistes** — Agents paralleles Frontiere 1 (`form_agent`, `policy_loader`, `image_agent` avec masque `YOLO26n-seg` + Stage-1 Vehicle Gate, `document_agent` PyMuPDF/RapidOCR, `audio_agent`).
3. **Montrer l'EvidenceStore et les identifiants de preuves** — Tableau `EvidenceStore` (`^ev-[a-z0-9-]+$`), clic sur une pilule de citation pour surligner la preuve source + JSON Schema valide.
4. **Afficher la decision, les citations et le score de fraude** — Verdict, clauses RAG (`BM25 + RRF`), waterfall explicable `Noisy-OR`, contrefactuels Frontiere 2 (`<1 ms`), et projet de lettre telechargeable.
5. **Executer un cas degrade et expliquer le comportement attendu** — Toggle *Hallucination LLM (`ev-invented-999`)*, photo hors-sujet (chat bloque par Stage-1 Vehicle Gate → `C-03`), photo reutilisee (`duplicate_image_phash` → `C-04`), ou police inconnue (`POL-UNKNOWN-999` → `C-03`).

## Questions de soutenance

- **Quelle partie est deterministe et quelle partie est probabiliste ?**
  - *Deterministe :* validation intake / magic bytes / anti-path-traversal ([`vericlaim/intake.py`](vericlaim/intake.py)), 6 regles de coherence inter-modale ([`vericlaim/consistency.py`](vericlaim/consistency.py)), arbre de priorite d'arbitrage et calcul franchise ([`vericlaim/arbiter.py`](vericlaim/arbiter.py)), validateur de citations 2 niveaux ([`vericlaim/rag/citation_validator.py`](vericlaim/rag/citation_validator.py)).
  - *Probabiliste / scoring :* vision 2-etages `YOLO26n` COCO Gate + `YOLO26n-seg` VehiDE ([`vericlaim/agents/image_agent.py`](vericlaim/agents/image_agent.py)), OCR `RapidOCR` sur PDF scannes ([`vericlaim/agents/document_agent.py`](vericlaim/agents/document_agent.py)), scoreur `Noisy-OR` / `Calibrated Logistic ML` ([`vericlaim/fraud.py`](vericlaim/fraud.py)) et LLM optionnel `LiteLLM`.
- **Comment empechez-vous l'arbitre d'utiliser une piece brute ?**
  - L'arbitre [`arbitrate()`](vericlaim/arbiter.py) ne recoit que l'objet Pydantic `EvidenceStore` (aucun chemin fichier ni `base_dir`). Le test automatise [`tests/test_blind_arbiter.py`](tests/test_blind_arbiter.py) supprime physiquement tous les fichiers bruts avant d'executer `arbitrate()` et verifie des sorties strictement identiques ; la WebApp re-verifie cet invariant en direct a chaque analyse.
- **Comment detectez-vous une citation inventee ?**
  - [`validate_citations()`](vericlaim/rag/citation_validator.py) impose 2 niveaux : (1) existence referentielle a 100 % dans l'`EvidenceStore` (`ev-*` et clauses RAG), et (2) preconditions logiques (ex. `covered` exige date + type + devis + clause `C-01`). Toute citation inventee leve `citation_invalid`, declenche jusqu'a 2 regenerations puis bascule sur le redacteur deterministe (50/50 fautes bloquees en benchmark).
- **Quels cas doivent obligatoirement etre transmis a un humain ?**
  - Piece obligatoire manquante, floue ou hors-vehicule (Stage-1 Gate), contrat inconnu, echec/crash d'un agent (`safe_run()`), audio sans moteur ASR disponible (`model_unavailable`) → `human_review` (`Clause C-03`). Contradiction materielle (date devis anterieure, ecart montant, zone incompatible, photo dupliquee pHash, EXIF antidate) ou score `>= 0.55` → `fraud_review` (`Clause C-04`) : **jamais de refus automatique pour suspicion de fraude**.
- **Qu'avez-vous mesure, et quelles erreurs restent non mesurees ?**
  - *Mesure :* `VeriClaim-400` (`N=300` hidden_test avec IC 95 % Bootstrap), `OOD-25` (Fraud F1 `0.600`), 30 devis FR (dont 5 scans OCR), sensibilite 3x3 (`0/300` bascules), indisponibilite par agent, et VehiDE sur `2 322` photos (`Box mAP@50 = 0.418`).
  - *Reste non mesure :* jeu terrain reel annote a l'aveugle par des gestionnaires externes (kit pret dans [`data/human_eval/human_cases.json`](data/human_eval/human_cases.json)), detection de panneaux carrosserie sur photos brutes non taguees (VehiDE classe le dommage, pas le panneau), et fraudes par collusion aux papiers parfaitement coherents (nos 6 FN observes).
