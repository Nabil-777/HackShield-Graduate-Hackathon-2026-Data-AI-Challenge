"""Blind Arbiter — renders traceable coverage & routing decisions reading ONLY EvidenceStore."""

from __future__ import annotations

from vericlaim.ports import ExplanationGeneratorPort
from vericlaim.rag.citation_validator import build_valid_citation_lookup, validate_citations
from vericlaim.schemas import DecisionOutput, ErrorState, EvidenceItem, EvidenceStore, FraudSignalDetail


def _dedupe(seq: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in seq:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _select_clauses(available_clauses: set[str], desired: list[str]) -> list[str]:
    return [c for c in desired if c in available_clauses]


def _aggregate_confidence(items: list[EvidenceItem]) -> float:
    if not items:
        return 0.5
    return round(min(1.0, max(0.0, sum(e.confidence for e in items) / len(items))), 3)


def arbitrate(
    store: EvidenceStore,
    fraud_risk: str = "low",
    fraud_details: list[FraudSignalDetail] | None = None,
    upstream_errors: list[ErrorState] | None = None,
    explainer: ExplanationGeneratorPort | None = None,
    fraud_threshold: float = 0.55,
    max_llm_retries: int = 2,
) -> tuple[DecisionOutput, bool, int]:
    """
    Render a traceable decision strictly from EvidenceStore (zero file-system access).
    Returns (DecisionOutput, citation_preconditions_met, regeneration_count).
    """
    by_id: dict[str, EvidenceItem] = {ev.evidence_id: ev for ev in store.evidences}
    valid_ev_ids, clause_map = build_valid_citation_lookup(store)
    avail_clauses = set(clause_map.keys())
    err_list = list(upstream_errors or [])
    details = list(fraud_details or [])

    ev_date = by_id.get("ev-form-incident-date")
    ev_type = by_id.get("ev-form-incident-type")
    ev_form_amt = by_id.get("ev-form-estimated-amount")
    ev_missing = by_id.get("ev-form-missing-attachments")
    ev_pol = by_id.get("ev-policy-coverage")
    ev_pol_missing = by_id.get("ev-policy-not-found")
    ev_doc_amt = by_id.get("ev-pdf-estimate-amount")

    usable_imgs = [
        ev for ev in store.evidences if ev.source_type == "image" and ev.attributes.get("usable") is True
    ]
    damaged_imgs = [ev for ev in usable_imgs if ev.attributes.get("damage_detected") is True]
    unusable_evidences = [
        ev for ev in store.evidences if ev.attributes.get("usable") is False
    ]

    event_type = str(ev_type.attributes.get("event_type", "unknown")) if ev_type else "unknown"
    in_period = ev_pol.attributes.get("in_effective_period") if ev_pol else None
    peril_covered = bool(ev_pol.attributes.get("peril_covered_by_policy")) if ev_pol else False
    deductible = float(ev_pol.attributes.get("deductible_eur", 0.0)) if ev_pol else 0.0
    doc_amount = float(ev_doc_amt.attributes.get("amount_eur", 0.0)) if ev_doc_amt else None

    factual_ids: list[str] = []
    clause_ids: list[str] = []
    eligible_eur = 0.0

    # Priority 1: Invalid core input / missing policy
    if ErrorState.INVALID_INPUT in err_list or ev_pol_missing is not None or ev_type is None:
        decision = "undetermined"
        route = "human_review"
        eff_fraud_risk = "unknown"
        factual_ids = [
            e.evidence_id
            for e in (ev_pol_missing, ev_type, ev_date, *unusable_evidences)
            if e is not None
        ]
        clause_ids = _select_clauses(avail_clauses, ["C-03"])
        explanation = (
            "Dossier incomplet ou entree invalide detectee lors de la validation : "
            "orientation vers une revue humaine conformement a la Clause C-03."
        )

    # Priority 2: Material fraud indicators on an allegedly covered peril (even if out of period)
    elif (
        event_type != "mechanical_failure"
        and (store.fraud.score >= fraud_threshold or store.consistency.status == "inconsistent")
        and ev_missing is None
        and not unusable_evidences
    ):
        decision = "undetermined"
        route = "fraud_review"
        eff_fraud_risk = "high" if store.fraud.score >= fraud_threshold else "medium"
        signal_ev_ids = [eid for d in details for eid in d.evidence_ids if eid in valid_ev_ids]
        factual_ids = _dedupe(
            signal_ev_ids
            + [
                e.evidence_id
                for e in (ev_date, ev_type, ev_form_amt, ev_doc_amt, *(damaged_imgs or usable_imgs))
                if e is not None
            ]
        )
        clause_ids = _select_clauses(avail_clauses, ["C-01", "C-04"])
        explanation = (
            "Incoherences materielles detectees entre les preuves du dossier (Clause C-01 & C-04). "
            "Ces signaux ne constituent pas une preuve de fraude mais exigent une revue specialisee."
        )

    # Priority 3: Categorically excluded peril (e.g., mechanical_failure C-02) or uncovered peril / outside period
    elif event_type == "mechanical_failure":
        decision = "not_covered"
        route = "automatic"
        eff_fraud_risk = "low" if store.fraud.score < 0.30 else "medium"
        factual_ids = [e.evidence_id for e in (ev_type, ev_date, ev_pol) if e is not None]
        clause_ids = _select_clauses(avail_clauses, ["C-02"])
        explanation = (
            "Sinistre non couvert : une panne mecanique sans collision assuree est exclue de la "
            "garantie dommages collision au titre de la Clause C-02."
        )

    elif in_period is False or not peril_covered:
        decision = "not_covered"
        route = "automatic"
        eff_fraud_risk = "low" if store.fraud.score < 0.30 else "medium"
        factual_ids = [e.evidence_id for e in (ev_date, ev_type, ev_pol) if e is not None]
        clause_ids = _select_clauses(avail_clauses, ["C-01", "C-02"][:1] if in_period is False else ["C-01"])
        reason = (
            "la date du sinistre est hors periode d'effet de la police"
            if in_period is False
            else f"le peril '{event_type}' n'est pas inclus dans les garanties souscrites"
        )
        explanation = f"Sinistre non couvert ({reason}, Clause C-01)."

    # Priority 4: Missing mandatory document, low image quality, or failed document extraction (Clause C-03)
    elif (
        ev_missing is not None
        or unusable_evidences
        or doc_amount is None
        or ErrorState.LOW_QUALITY in err_list
        or ErrorState.EXTRACTION_FAILED in err_list
    ):
        decision = "undetermined"
        route = "human_review"
        eff_fraud_risk = "unknown" if fraud_risk == "unknown" else fraud_risk
        factual_ids = [
            e.evidence_id
            for e in (ev_missing, ev_type, ev_date, *usable_imgs, *unusable_evidences)
            if e is not None
        ]
        clause_ids = _select_clauses(avail_clauses, ["C-03"])
        explanation = (
            "Preuve justificative obligatoire manquante ou inexploitable : conformément a la Clause C-03, "
            "l'absence de piece ne prouve pas une fraude mais requiert une revue humaine."
        )

    # Priority 5: Ambiguous consistency or elevated fraud score
    elif store.consistency.status == "ambiguous" or store.fraud.score >= 0.35:
        decision = "undetermined"
        route = "fraud_review" if store.fraud.score >= fraud_threshold else "human_review"
        eff_fraud_risk = "high" if route == "fraud_review" else "medium"
        factual_ids = [
            e.evidence_id
            for e in (ev_date, ev_type, ev_form_amt, ev_doc_amt, *(damaged_imgs or usable_imgs), ev_pol)
            if e is not None
        ]
        clause_ids = _select_clauses(
            avail_clauses, ["C-01", "C-04"] if route == "fraud_review" else ["C-03"]
        )
        explanation = (
            "Ambiguite inter-pieces detectee : transmission a un gestionnaire humain pour verification."
        )

    # Priority 6: Covered, consistent, complete evidence
    else:
        decision = "covered"
        route = "automatic"
        eff_fraud_risk = "low"
        eligible_eur = round(max(0.0, doc_amount - deductible), 2)
        factual_ids = [
            e.evidence_id
            for e in (ev_date, ev_type, ev_doc_amt, *(damaged_imgs or usable_imgs), ev_pol)
            if e is not None
        ]
        desired_clauses = ["C-01", "C-05"] if deductible > 0 else ["C-01"]
        clause_ids = _select_clauses(avail_clauses, desired_clauses)
        explanation = (
            f"Collision couverte et preuves coherentes (Clause C-01). "
            f"Montant eligible : devis de {doc_amount:.2f} EUR moins franchise de {deductible:.2f} EUR "
            f"= {eligible_eur:.2f} EUR (Clause C-05)."
        )

    # Ensure at least one valid citation exists in all edge cases
    factual_ids = [eid for eid in _dedupe(factual_ids) if eid in valid_ev_ids]
    if not factual_ids and store.evidences:
        factual_ids = [store.evidences[0].evidence_id]

    contract_ev_ids = [clause_map[c] for c in clause_ids if c in clause_map]
    all_ev_ids = _dedupe(factual_ids + contract_ev_ids)
    combined_citations = _dedupe(factual_ids + clause_ids)

    cited_items = [by_id[eid] for eid in all_ev_ids if eid in by_id]
    confidence = _aggregate_confidence(cited_items)
    needs_review = route in {"human_review", "fraud_review"}
    if needs_review and ErrorState.NEEDS_HUMAN_REVIEW not in err_list:
        err_list.append(ErrorState.NEEDS_HUMAN_REVIEW)

    draft = DecisionOutput(
        claim_id=store.claim_id,
        decision=decision,  # type: ignore[arg-type]
        coverage_decision=decision,  # type: ignore[arg-type]
        route=route,  # type: ignore[arg-type]
        fraud_risk=eff_fraud_risk,  # type: ignore[arg-type]
        fraud_score=store.fraud.score,
        fraud_signals=store.fraud.signals if eff_fraud_risk in {"medium", "high"} else [],
        fraud_signal_details=details,
        eligible_amount_eur=eligible_eur,
        citations=combined_citations,
        evidence_ids=all_ev_ids,
        clause_citations=clause_ids,
        confidence=confidence,
        needs_human_review=needs_review,
        error_states=err_list,
        explanation=explanation,
    )

    regenerations = 0
    if explainer is not None:
        for _ in range(max_llm_retries):
            try:
                cand_text, cand_citations = explainer.generate_explanation(store, draft)
                check = validate_citations(store, cand_citations, draft.decision, draft.route)
                if check.referential_valid and check.preconditions_met:
                    draft.explanation = cand_text
                    draft.citations = _dedupe(cand_citations)
                    break
                regenerations += 1
                if ErrorState.CITATION_INVALID not in draft.error_states:
                    draft.error_states.append(ErrorState.CITATION_INVALID)
            except Exception:
                if ErrorState.MODEL_UNAVAILABLE not in draft.error_states:
                    draft.error_states.append(ErrorState.MODEL_UNAVAILABLE)
                break

    final_report = validate_citations(store, draft.citations, draft.decision, draft.route)
    if not final_report.referential_valid:
        # Hard safety net: strip any invalid ID so 0% invalid citations leaves the arbiter
        draft.citations = [
            c for c in draft.citations if c in valid_ev_ids or c in clause_map
        ] or combined_citations
        final_report = validate_citations(store, draft.citations, draft.decision, draft.route)

    return draft, final_report.preconditions_met, regenerations
