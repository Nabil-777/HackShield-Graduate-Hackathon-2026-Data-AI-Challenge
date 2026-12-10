# Projet de Notification — Dossier `CLM-SYN-002`

**Emetteur :** VeriClaim Mutual (Prototype d'arbitrage assiste — Donnees synthetiques)
**Statut de couverture :** `undetermined`
**Orientation (Routage) :** `human_review`
**Niveau de risque fraude :** `unknown` (score : `0.08`)

## Synthese de l'examen

Preuve justificative obligatoire manquante ou inexploitable : conformément a la Clause C-03, l'absence de piece ne prouve pas une fraude mais requiert une revue humaine.

## Prochaine etape (Humain dans la boucle)

Votre dossier a ete oriente vers un gestionnaire specialise afin de verifier les elements ci-dessous. Aucune conclusion defavorable automatique n'est prononcee.

## Preuves et clauses contractuelles citees

- `ev-form-missing-attachments` (*form*, `synthetic-dataset/claims.json#/attachments`) : Pieces justificatives obligatoires absentes du dossier : repair_estimate_document.
- `ev-form-incident-type` (*form*, `synthetic-dataset/claims.json#/incident/type`) : Type de sinistre normalise : 'collision' (description : Front impact at low speed.).
- `ev-form-incident-date` (*form*, `synthetic-dataset/claims.json#/incident/date`) : La date du sinistre declaree est le 2026-11-20.
- `ev-image-damage-front-bumper` (*image*, `damage-front-bumper.svg#front_bumper`) : L'illustration damage-front-bumper.svg ne montre aucun dommage notable sur la zone 'front_bumper'.
- Clause contractuelle `C-03`

## Observations de coherence inter-pieces

- Collision declaree (ev-form-incident-type) mais aucune image fournie (ev-image-damage-front-bumper) ne montre de dommage visible.
