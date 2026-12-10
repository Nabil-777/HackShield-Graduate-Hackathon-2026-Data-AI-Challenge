"""Boundary-2 Counterfactual Explainer — 'What would change the decision?' (zero file-system access)."""

from __future__ import annotations

from typing import Any

from vericlaim.arbiter import arbitrate
from vericlaim.consistency import audit_consistency
from vericlaim.fraud import evaluate_fraud
from vericlaim.schemas import DecisionOutput, EvidenceStore


def compute_counterfactuals(
    store: EvidenceStore,
    baseline: DecisionOutput,
    *,
    fraud_threshold: float = 0.55,
) -> list[dict[str, Any]]:
    """
    Leave-one-evidence-group-out ablation strictly over EvidenceStore (Boundary 2).
    Demonstrates which extracted evidences are decisive for the rendered arbitration outcome.
    """
    by_id = {ev.evidence_id: ev for ev in store.evidences}
    img_ids = [ev.evidence_id for ev in store.evidences if ev.source_type == "image"]
    pdf_ids = [ev.evidence_id for ev in store.evidences if ev.source_type == "pdf"]

    scenarios: list[tuple[str, list[str]]] = [
        ("Sans le devis PDF complet", pdf_ids),
        ("Sans la date du devis seul", [eid for eid in ("ev-pdf-estimate-date",) if eid in by_id]),
        ("Sans le montant declare (formulaire)", [eid for eid in ("ev-form-estimated-amount",) if eid in by_id]),
        ("Sans les photos vehicule", img_ids),
    ]

    results: list[dict[str, Any]] = []
    for label, drop_ids in scenarios:
        if not drop_ids:
            continue
        drop_set = set(drop_ids)
        ablated_evidences = [ev.model_copy(deep=True) for ev in store.evidences if ev.evidence_id not in drop_set]
        ablated_store = EvidenceStore(
            claim_id=store.claim_id,
            domain=store.domain,
            evidences=ablated_evidences,
        )
        consistency_sec, findings = audit_consistency(ablated_store)
        ablated_store.consistency = consistency_sec
        fraud_eval = evaluate_fraud(
            ablated_store,
            findings,
            scorer_mode="noisy_or",
            review_threshold=fraud_threshold,
        )
        ablated_store.fraud = fraud_eval.section
        new_dec, _, _ = arbitrate(
            ablated_store,
            fraud_risk=fraud_eval.risk_band,
            fraud_details=fraud_eval.details,
            fraud_threshold=fraud_threshold,
        )
        flipped = (
            new_dec.decision != baseline.decision
            or new_dec.route != baseline.route
            or abs(new_dec.eligible_amount_eur - baseline.eligible_amount_eur) > 1e-2
        )
        if flipped:
            summary = (
                f"Bascule : {baseline.decision}/{baseline.route} ({baseline.eligible_amount_eur:.0f} EUR) "
                f"-> {new_dec.decision}/{new_dec.route} ({new_dec.eligible_amount_eur:.0f} EUR)"
            )
        else:
            summary = (
                f"Decision maintenue : {new_dec.decision}/{new_dec.route} "
                f"(score fraude {new_dec.fraud_score:.2f})"
            )
        results.append(
            {
                "intervention": label,
                "dropped_ids": drop_ids,
                "flipped": flipped,
                "new_decision": new_dec.decision,
                "new_route": new_dec.route,
                "new_eligible_amount_eur": new_dec.eligible_amount_eur,
                "new_fraud_score": new_dec.fraud_score,
                "summary": summary,
            }
        )
    return results
