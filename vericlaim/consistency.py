"""Cross-Modal Consistency Auditor — operates strictly on EvidenceStore (Boundary 2)."""

from __future__ import annotations

from dataclasses import dataclass, field

from vericlaim.intake import parse_iso_date
from vericlaim.schemas import ConsistencySection, EvidenceItem, EvidenceStore


@dataclass
class ConsistencyFinding:
    code: str
    severity: str  # "info" | "ambiguous" | "inconsistent"
    message: str
    evidence_ids: list[str] = field(default_factory=list)


def audit_consistency(store: EvidenceStore) -> tuple[ConsistencySection, list[ConsistencyFinding]]:
    """Run 6 deterministic cross-modal checks over EvidenceStore items."""
    by_id: dict[str, EvidenceItem] = {ev.evidence_id: ev for ev in store.evidences}
    findings: list[ConsistencyFinding] = []

    ev_date = by_id.get("ev-form-incident-date")
    ev_type = by_id.get("ev-form-incident-type")
    ev_form_amt = by_id.get("ev-form-estimated-amount")
    ev_pol = by_id.get("ev-policy-coverage")
    ev_doc_amt = by_id.get("ev-pdf-estimate-amount")
    ev_doc_date = by_id.get("ev-pdf-estimate-date")
    ev_doc_zone = by_id.get("ev-pdf-repair-zone")

    event_type = str(ev_type.attributes.get("event_type", "unknown")) if ev_type else "unknown"
    is_categorically_excluded_peril = event_type == "mechanical_failure"

    inc_date = parse_iso_date(ev_date.attributes.get("incident_date")) if ev_date else None
    est_date = parse_iso_date(ev_doc_date.attributes.get("estimate_date")) if ev_doc_date else None

    # 1. Document relevance vs honest excluded peril (e.g., CLM-SYN-004)
    if is_categorically_excluded_peril and ev_doc_zone:
        doc_zones = set(ev_doc_zone.attributes.get("zones", []))
        if doc_zones and "engine" not in doc_zones:
            findings.append(
                ConsistencyFinding(
                    code="irrelevant_attachment",
                    severity="info",
                    message=(
                        f"Piece jointe hors-perimetre ({ev_doc_zone.evidence_id}: zones={sorted(doc_zones)}) "
                        f"sur un sinistre declare honnetement en '{event_type}' ({ev_type.evidence_id if ev_type else 'form'})."
                    ),
                    evidence_ids=[
                        e.evidence_id for e in (ev_type, ev_doc_zone) if e is not None
                    ],
                )
            )

    # 2. Temporal consistency: estimate date before incident date
    if inc_date and est_date and est_date < inc_date and not is_categorically_excluded_peril:
        delta_days = (inc_date - est_date).days
        findings.append(
            ConsistencyFinding(
                code="pre_incident_estimate",
                severity="inconsistent",
                message=(
                    f"Contradiction temporelle : le devis ({ev_doc_date.evidence_id}: {est_date}) "
                    f"est anterieur de {delta_days} jour(s) a la date du sinistre declaree "
                    f"({ev_date.evidence_id}: {inc_date})."
                ),
                evidence_ids=[ev_date.evidence_id, ev_doc_date.evidence_id],
            )
        )

    # 3. Policy effective period check
    if ev_pol and ev_pol.attributes.get("in_effective_period") is False:
        findings.append(
            ConsistencyFinding(
                code="outside_policy_period",
                severity="ambiguous",
                message=(
                    f"Date de sinistre ({ev_date.evidence_id if ev_date else 'n/a'}) hors periode "
                    f"de validite de la police ({ev_pol.evidence_id})."
                ),
                evidence_ids=[e.evidence_id for e in (ev_date, ev_pol) if e is not None],
            )
        )

    # 4. Financial consistency: declared amount vs repair estimate amount
    if ev_form_amt and ev_doc_amt and not is_categorically_excluded_peril:
        f_amt = float(ev_form_amt.attributes.get("estimated_amount_eur", 0.0))
        d_amt = float(ev_doc_amt.attributes.get("amount_eur", 0.0))
        if d_amt > 0 and f_amt > 0:
            ratio = f_amt / d_amt
            if ratio >= 2.0 or ratio <= 0.45:
                findings.append(
                    ConsistencyFinding(
                        code="major_amount_discrepancy",
                        severity="inconsistent",
                        message=(
                            f"Ecart financier majeur (ratio {ratio:.2f}x) entre le montant declare "
                            f"({ev_form_amt.evidence_id}: {f_amt:.0f} EUR) et le devis "
                            f"({ev_doc_amt.evidence_id}: {d_amt:.0f} EUR)."
                        ),
                        evidence_ids=[ev_form_amt.evidence_id, ev_doc_amt.evidence_id],
                    )
                )
            elif ratio >= 1.40 or ratio <= 0.65:
                findings.append(
                    ConsistencyFinding(
                        code="moderate_amount_discrepancy",
                        severity="ambiguous",
                        message=(
                            f"Ecart financier modere (ratio {ratio:.2f}x) entre formulaire "
                            f"({ev_form_amt.evidence_id}) et devis ({ev_doc_amt.evidence_id})."
                        ),
                        evidence_ids=[ev_form_amt.evidence_id, ev_doc_amt.evidence_id],
                    )
                )

    # 5. Spatial & visual consistency across usable images, form, and estimate
    usable_imgs = [
        ev
        for ev in store.evidences
        if ev.source_type == "image" and ev.attributes.get("usable") is True
    ]
    damaged_imgs = [ev for ev in usable_imgs if ev.attributes.get("damage_detected") is True]

    if usable_imgs and not damaged_imgs and event_type == "collision":
        img_ids = [ev.evidence_id for ev in usable_imgs]
        findings.append(
            ConsistencyFinding(
                code="no_visual_damage_for_collision",
                severity="ambiguous",
                message=(
                    f"Collision declaree ({ev_type.evidence_id if ev_type else 'form'}) mais aucune "
                    f"image fournie ({', '.join(img_ids)}) ne montre de dommage visible."
                ),
                evidence_ids=([ev_type.evidence_id] if ev_type else []) + img_ids,
            )
        )

    if damaged_imgs and ev_type:
        declared_zones = set(ev_type.attributes.get("declared_zones", []))
        img_zones = {
            str(ev.attributes.get("zone"))
            for ev in damaged_imgs
            if ev.attributes.get("zone") not in (None, "unknown")
        }
        if declared_zones and img_zones and declared_zones.isdisjoint(img_zones):
            findings.append(
                ConsistencyFinding(
                    code="zone_mismatch_form_vs_image",
                    severity="inconsistent",
                    message=(
                        f"Zone declaree ({sorted(declared_zones)} dans {ev_type.evidence_id}) "
                        f"incompatible avec la zone endommagee sur l'image ({sorted(img_zones)})."
                    ),
                    evidence_ids=[ev_type.evidence_id] + [ev.evidence_id for ev in damaged_imgs],
                )
            )
        if ev_doc_zone and not is_categorically_excluded_peril:
            doc_zones = set(ev_doc_zone.attributes.get("zones", []))
            if doc_zones and img_zones and doc_zones.isdisjoint(img_zones):
                findings.append(
                    ConsistencyFinding(
                        code="zone_mismatch_doc_vs_image",
                        severity="inconsistent",
                        message=(
                            f"Zone du devis ({sorted(doc_zones)} dans {ev_doc_zone.evidence_id}) "
                            f"incompatible avec l'image ({sorted(img_zones)})."
                        ),
                        evidence_ids=[ev_doc_zone.evidence_id] + [ev.evidence_id for ev in damaged_imgs],
                    )
                )

    # 6. Severity vs visual damage & EXIF/pHash checks
    if damaged_imgs and ev_type and ev_form_amt and not is_categorically_excluded_peril:
        declared_sev = str(ev_type.attributes.get("declared_severity", "unknown"))
        f_amt = float(ev_form_amt.attributes.get("estimated_amount_eur", 0.0))
        img_sevs = {str(ev.attributes.get("severity", "unknown")) for ev in damaged_imgs}
        if declared_sev == "severe" and f_amt >= 6000 and img_sevs <= {"none", "minor", "moderate"}:
            if "severe" not in img_sevs:
                findings.append(
                    ConsistencyFinding(
                        code="severity_cost_mismatch",
                        severity="ambiguous" if "moderate" in img_sevs else "inconsistent",
                        message=(
                            f"Severite/montant eleves declares ({f_amt:.0f} EUR, '{declared_sev}' dans "
                            f"{ev_form_amt.evidence_id}) face a un dommage visuel '{sorted(img_sevs)[0]}' "
                            f"({damaged_imgs[0].evidence_id})."
                        ),
                        evidence_ids=[ev_type.evidence_id, ev_form_amt.evidence_id, damaged_imgs[0].evidence_id],
                    )
                )

    for img_ev in usable_imgs:
        dup_claim = img_ev.attributes.get("duplicate_of_claim_id")
        if dup_claim:
            findings.append(
                ConsistencyFinding(
                    code="duplicate_image_phash",
                    severity="inconsistent",
                    message=(
                        f"Image {img_ev.evidence_id} quasi-identique (pHash) a une piece deja soumise "
                        f"dans le dossier {dup_claim}."
                    ),
                    evidence_ids=[img_ev.evidence_id],
                )
            )
        exif_dt = parse_iso_date(img_ev.attributes.get("exif_date"))
        if exif_dt and inc_date and exif_dt < inc_date:
            findings.append(
                ConsistencyFinding(
                    code="exif_before_incident",
                    severity="inconsistent",
                    message=(
                        f"Metadonnee EXIF de {img_ev.evidence_id} ({exif_dt}) anterieure a la date "
                        f"du sinistre ({inc_date})."
                    ),
                    evidence_ids=[img_ev.evidence_id] + ([ev_date.evidence_id] if ev_date else []),
                )
            )

    severities = {f.severity for f in findings}
    if "inconsistent" in severities:
        status = "inconsistent"
    elif "ambiguous" in severities:
        status = "ambiguous"
    else:
        status = "consistent"

    section = ConsistencySection(
        status=status,
        issues=[f.message for f in findings],
    )
    return section, findings
