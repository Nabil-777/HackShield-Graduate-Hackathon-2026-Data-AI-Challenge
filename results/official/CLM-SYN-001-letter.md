# Projet de Notification — Dossier `CLM-SYN-001`

**Emetteur :** VeriClaim Mutual (Prototype d'arbitrage assiste — Donnees synthetiques)
**Statut de couverture :** `covered`
**Orientation (Routage) :** `automatic`
**Niveau de risque fraude :** `low` (score : `0.08`)

## Synthese de l'examen

Collision couverte et preuves coherentes (Clause C-01). Montant eligible : devis de 1850.00 EUR moins franchise de 300.00 EUR = 1550.00 EUR (Clause C-05).

## Proposition de reglement

- **Montant net eligible a indemnisation :** **1550.00 EUR**

## Preuves et clauses contractuelles citees

- `ev-form-incident-date` (*form*, `synthetic-dataset/claims.json#/incident/date`) : La date du sinistre declaree est le 2026-11-17.
- `ev-form-incident-type` (*form*, `synthetic-dataset/claims.json#/incident/type`) : Type de sinistre normalise : 'collision' (description : Lateral impact while parking.).
- `ev-pdf-estimate-amount` (*pdf*, `repair-estimate.txt#Montant total TTC`) : Le devis de reparation (repair-estimate.txt) indique un montant de 1850.00 EUR TTC.
- `ev-image-damage-left-side` (*image*, `damage-left-side.svg#front_left`) : L'image synthetique damage-left-side.svg montre un dommage (moderate) sur la zone 'front_left'.
- `ev-policy-coverage` (*contract*, `policies.json#POL-SYN-AUTO-001`) : Police POL-SYN-AUTO-001 (auto-premium) : garanties actives = collision_damage, theft, glass, franchise = 300.00 EUR.
- Clause contractuelle `C-01`
- Clause contractuelle `C-05`
