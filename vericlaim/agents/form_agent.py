"""Form Agent — extracts normalized claim form facts into EvidenceStore."""

from __future__ import annotations

from vericlaim.ontology import infer_declared_severity, infer_event_type
from vericlaim.schemas import CanonicalClaim, EvidenceItem


def run_form_agent(claim: CanonicalClaim, source_name: str = "claim.json") -> list[EvidenceItem]:
    """Emit atomic form evidences with deterministic IDs compliant with ^ev-[a-z0-9-]+$."""
    evidences: list[EvidenceItem] = []

    if claim.incident_date is not None:
        evidences.append(
            EvidenceItem(
                evidence_id="ev-form-incident-date",
                source_type="form",
                source_ref=f"{source_name}#/incident/date",
                claim=f"La date du sinistre declaree est le {claim.incident_date.isoformat()}.",
                confidence=1.0,
                attributes={
                    "incident_date": claim.incident_date.isoformat(),
                    "declared_at": claim.declared_at,
                },
            )
        )

    desc_inferred = infer_event_type(None, claim.description)
    type_consistent = desc_inferred in (claim.canonical_event_type, desc_inferred.UNKNOWN)
    evidences.append(
        EvidenceItem(
            evidence_id="ev-form-incident-type",
            source_type="form",
            source_ref=f"{source_name}#/incident/type",
            claim=(
                f"Type de sinistre normalise : '{claim.canonical_event_type.value}' "
                f"(description : {claim.description or 'non renseignee'})."
            ),
            confidence=0.98 if type_consistent else 0.72,
            attributes={
                "event_type": claim.canonical_event_type.value,
                "declared_type_raw": claim.declared_event_type,
                "description_inferred_type": desc_inferred.value,
                "declared_zones": [z.value for z in claim.declared_zones],
                "declared_severity": infer_declared_severity(
                    claim.description, claim.estimated_amount_eur
                ).value,
                "description": claim.description,
            },
        )
    )

    if claim.estimated_amount_eur is not None:
        evidences.append(
            EvidenceItem(
                evidence_id="ev-form-estimated-amount",
                source_type="form",
                source_ref=f"{source_name}#/estimated_amount_eur",
                claim=f"Montant estime declare sur le formulaire : {claim.estimated_amount_eur:.2f} EUR.",
                confidence=1.0,
                attributes={"estimated_amount_eur": claim.estimated_amount_eur},
            )
        )

    if claim.missing_required_kinds:
        evidences.append(
            EvidenceItem(
                evidence_id="ev-form-missing-attachments",
                source_type="form",
                source_ref=f"{source_name}#/attachments",
                claim=(
                    "Pieces justificatives obligatoires absentes du dossier : "
                    f"{', '.join(claim.missing_required_kinds)}."
                ),
                confidence=1.0,
                attributes={"missing_required_kinds": claim.missing_required_kinds},
            )
        )

    return evidences
