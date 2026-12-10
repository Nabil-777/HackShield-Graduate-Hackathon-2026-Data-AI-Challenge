# Projet de Notification — Dossier `CLM-SYN-004`

**Emetteur :** VeriClaim Mutual (Prototype d'arbitrage assiste — Donnees synthetiques)
**Statut de couverture :** `not_covered`
**Orientation (Routage) :** `automatic`
**Niveau de risque fraude :** `low` (score : `0.08`)

## Synthese de l'examen

Sinistre non couvert : une panne mecanique sans collision assuree est exclue de la garantie dommages collision au titre de la Clause C-02.

## Preuves et clauses contractuelles citees

- `ev-form-incident-type` (*form*, `synthetic-dataset/claims.json#/incident/type`) : Type de sinistre normalise : 'mechanical_failure' (description : Engine failure without a collision.).
- `ev-form-incident-date` (*form*, `synthetic-dataset/claims.json#/incident/date`) : La date du sinistre declaree est le 2026-11-28.
- `ev-policy-coverage` (*contract*, `policies.json#POL-SYN-AUTO-004`) : Police POL-SYN-AUTO-004 (auto-basic) : garanties actives = third_party_liability, franchise = 0.00 EUR.
- Clause contractuelle `C-02`

## Observations de coherence inter-pieces

- Piece jointe hors-perimetre (ev-pdf-repair-zone: zones=['front_bumper', 'front_left']) sur un sinistre declare honnetement en 'mechanical_failure' (ev-form-incident-type).
