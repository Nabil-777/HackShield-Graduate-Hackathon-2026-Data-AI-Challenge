# Projet de Notification — Dossier `CLM-SYN-003`

**Emetteur :** VeriClaim Mutual (Prototype d'arbitrage assiste — Donnees synthetiques)
**Statut de couverture :** `undetermined`
**Orientation (Routage) :** `fraud_review`
**Niveau de risque fraude :** `high` (score : `0.94`)

## Synthese de l'examen

Incoherences materielles detectees entre les preuves du dossier (Clause C-01 & C-04). Ces signaux ne constituent pas une preuve de fraude mais exigent une revue specialisee.

## Prochaine etape (Humain dans la boucle)

Votre dossier a ete oriente vers un gestionnaire specialise afin de verifier les elements ci-dessous. Aucune conclusion defavorable automatique n'est prononcee.

## Preuves et clauses contractuelles citees

- `ev-form-incident-date` (*form*, `synthetic-dataset/claims.json#/incident/date`) : La date du sinistre declaree est le 2026-11-25.
- `ev-pdf-estimate-date` (*pdf*, `repair-estimate.txt#Date du devis`) : Le devis de reparation (repair-estimate.txt) est date du 2026-11-18.
- `ev-form-estimated-amount` (*form*, `synthetic-dataset/claims.json#/estimated_amount_eur`) : Montant estime declare sur le formulaire : 9800.00 EUR.
- `ev-pdf-estimate-amount` (*pdf*, `repair-estimate.txt#Montant total TTC`) : Le devis de reparation (repair-estimate.txt) indique un montant de 1850.00 EUR TTC.
- `ev-form-incident-type` (*form*, `synthetic-dataset/claims.json#/incident/type`) : Type de sinistre normalise : 'collision' (description : Major damage reported after an alleged overnight incident.).
- `ev-image-damage-left-side` (*image*, `damage-left-side.svg#front_left`) : L'image synthetique damage-left-side.svg montre un dommage (moderate) sur la zone 'front_left'.
- Clause contractuelle `C-01`
- Clause contractuelle `C-04`

## Observations de coherence inter-pieces

- Contradiction temporelle : le devis (ev-pdf-estimate-date: 2026-11-18) est anterieur de 7 jour(s) a la date du sinistre declaree (ev-form-incident-date: 2026-11-25).
- Ecart financier majeur (ratio 5.30x) entre le montant declare (ev-form-estimated-amount: 9800 EUR) et le devis (ev-pdf-estimate-amount: 1850 EUR).
- Severite/montant eleves declares (9800 EUR, 'severe' dans ev-form-estimated-amount) face a un dommage visuel 'moderate' (ev-image-damage-left-side).
