"""Two-tier Citation Validator: Tier 1 (Referential Integrity) + Tier 2 (Logical Precondition Support)."""

from __future__ import annotations

from dataclasses import dataclass

from vericlaim.schemas import EvidenceStore


@dataclass(frozen=True)
class CitationValidationReport:
    referential_valid: bool
    invalid_ids: list[str]
    preconditions_met: bool
    missing_preconditions: list[str]


def build_valid_citation_lookup(store: EvidenceStore) -> tuple[set[str], dict[str, str]]:
    """Return (valid_evidence_ids, clause_id_to_evidence_id) from EvidenceStore."""
    ev_ids: set[str] = set()
    clause_map: dict[str, str] = {}
    for ev in store.evidences:
        ev_ids.add(ev.evidence_id)
        clause_id = ev.attributes.get("clause_id")
        if ev.source_type == "contract" and isinstance(clause_id, str):
            clause_map[clause_id] = ev.evidence_id
    return ev_ids, clause_map


def validate_citations(
    store: EvidenceStore,
    citations: list[str],
    decision: str,
    route: str,
) -> CitationValidationReport:
    """Validate both Tier 1 (every citation exists in EvidenceStore) and Tier 2 (logical preconditions)."""
    valid_ev_ids, clause_map = build_valid_citation_lookup(store)
    invalid_ids = [c for c in citations if c not in valid_ev_ids and c not in clause_map]

    ev_by_id = {ev.evidence_id: ev for ev in store.evidences}
    cited_ev_objs = [
        ev_by_id[c]
        for c in citations
        if c in ev_by_id
    ] + [
        ev_by_id[clause_map[c]]
        for c in citations
        if c in clause_map and clause_map[c] in ev_by_id
    ]
    cited_clauses = {
        c if c in clause_map else str(ev_by_id[c].attributes.get("clause_id", ""))
        for c in citations
        if c in clause_map or c in ev_by_id
    }
    cited_sources = {ev.source_type for ev in cited_ev_objs}

    missing_pre: list[str] = []
    if not citations:
        missing_pre.append("at_least_one_citation")

    if decision == "covered" and route == "automatic":
        if "form" not in cited_sources:
            missing_pre.append("form_evidence")
        if "pdf" not in cited_sources:
            missing_pre.append("estimate_amount_evidence")
        if "C-01" not in cited_clauses:
            missing_pre.append("clause_C-01")
        pol = ev_by_id.get("ev-policy-coverage")
        deductible = float(pol.attributes.get("deductible_eur", 0.0)) if pol else 0.0
        if deductible > 0 and "C-05" not in cited_clauses:
            missing_pre.append("clause_C-05")

    elif decision == "not_covered":
        if "form" not in cited_sources and "contract" not in cited_sources:
            missing_pre.append("event_or_policy_evidence")
        if not (cited_clauses & {"C-01", "C-02", "C-07", "C-08", "C-10"}):
            missing_pre.append("exclusion_or_period_clause")

    elif route == "fraud_review":
        if "C-04" not in cited_clauses:
            missing_pre.append("clause_C-04")
        if len(cited_ev_objs) < 2:
            missing_pre.append("conflicting_factual_evidences")

    elif route == "human_review":
        if "C-03" not in cited_clauses:
            missing_pre.append("clause_C-03")

    return CitationValidationReport(
        referential_valid=len(invalid_ids) == 0 and len(citations) > 0,
        invalid_ids=invalid_ids,
        preconditions_met=len(missing_pre) == 0,
        missing_preconditions=missing_pre,
    )
