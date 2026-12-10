"""Policy Loader — emits structured policy coverage & deductible evidences into EvidenceStore."""

from __future__ import annotations

from vericlaim.ontology import EVENT_TO_REQUIRED_COVERAGE
from vericlaim.schemas import CanonicalClaim, EvidenceItem


def run_policy_loader(claim: CanonicalClaim) -> list[EvidenceItem]:
    """Emit structured policy metadata into EvidenceStore so downstream agents stay blind to raw files."""
    pol = claim.policy
    if not pol.found:
        return [
            EvidenceItem(
                evidence_id="ev-policy-not-found",
                source_type="contract",
                source_ref=f"policies#{pol.policy_id}",
                claim=f"Aucune police active trouvee pour l'identifiant {pol.policy_id}.",
                confidence=1.0,
                attributes={"policy_id": pol.policy_id, "found": False},
            )
        ]

    cov_list = [c.value for c in pol.coverages]
    req_cov = EVENT_TO_REQUIRED_COVERAGE.get(claim.canonical_event_type)
    peril_covered_by_policy = bool(req_cov and req_cov in pol.coverages)

    in_period: bool | None = None
    if claim.incident_date and pol.effective_from and pol.effective_to:
        in_period = pol.effective_from <= claim.incident_date <= pol.effective_to

    days_since_inception: int | None = None
    if claim.incident_date and pol.effective_from:
        days_since_inception = (claim.incident_date - pol.effective_from).days

    return [
        EvidenceItem(
            evidence_id="ev-policy-coverage",
            source_type="contract",
            source_ref=f"policies.json#{pol.policy_id}",
            claim=(
                f"Police {pol.policy_id} ({pol.product}) : garanties actives = "
                f"{', '.join(cov_list) or 'aucune'}, franchise = {pol.deductible_eur:.2f} EUR."
            ),
            confidence=1.0,
            attributes={
                "policy_id": pol.policy_id,
                "product": pol.product,
                "coverages": cov_list,
                "deductible_eur": pol.deductible_eur,
                "effective_from": pol.effective_from.isoformat() if pol.effective_from else None,
                "effective_to": pol.effective_to.isoformat() if pol.effective_to else None,
                "in_effective_period": in_period,
                "days_since_inception": days_since_inception,
                "required_coverage_for_event": req_cov.value if req_cov else None,
                "peril_covered_by_policy": peril_covered_by_policy,
            },
        )
    ]
