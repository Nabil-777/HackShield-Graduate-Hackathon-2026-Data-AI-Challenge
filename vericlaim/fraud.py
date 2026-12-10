"""Explainable Fraud Aggregator — Noisy-OR + Calibrated ML feature vector & attributions (Boundary 2)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from vericlaim.consistency import ConsistencyFinding
from vericlaim.intake import parse_iso_date
from vericlaim.schemas import EvidenceStore, FraudSection, FraudSignalDetail

FraudRiskBand = Literal["low", "medium", "high", "unknown"]

_SIGNAL_WEIGHTS: dict[str, float] = {
    "duplicate_image_phash": 0.82,
    "pre_incident_estimate": 0.72,
    "exif_before_incident": 0.70,
    "major_amount_discrepancy": 0.62,
    "zone_mismatch_form_vs_image": 0.58,
    "zone_mismatch_doc_vs_image": 0.55,
    "severity_cost_mismatch": 0.42,
    "moderate_amount_discrepancy": 0.28,
    "early_policy_claim": 0.25,
    "late_reporting_delay": 0.22,
}

FEATURE_NAMES: tuple[str, ...] = (
    "pre_incident_estimate",
    "amount_ratio_excess",
    "zone_contradiction",
    "severity_cost_mismatch",
    "duplicate_image_phash",
    "exif_before_incident",
    "early_policy_claim",
    "late_reporting_delay",
)


@dataclass(frozen=True)
class FraudEvaluation:
    section: FraudSection
    risk_band: FraudRiskBand
    details: list[FraudSignalDetail]
    feature_vector: dict[str, float]


def extract_fraud_features(
    store: EvidenceStore,
    findings: list[ConsistencyFinding],
) -> dict[str, float]:
    """Extract an 8-dimensional interpretable feature vector purely from EvidenceStore & findings."""
    codes = {f.code for f in findings}
    by_id = {ev.evidence_id: ev for ev in store.evidences}

    ev_form_amt = by_id.get("ev-form-estimated-amount")
    ev_doc_amt = by_id.get("ev-pdf-estimate-amount")
    ev_type = by_id.get("ev-form-incident-type")
    ev_pol = by_id.get("ev-policy-coverage")
    ev_date = by_id.get("ev-form-incident-date")

    is_excluded_honest = (
        ev_type is not None and ev_type.attributes.get("event_type") == "mechanical_failure"
    )

    ratio_excess = 0.0
    if ev_form_amt and ev_doc_amt and not is_excluded_honest:
        f_amt = float(ev_form_amt.attributes.get("estimated_amount_eur", 0.0))
        d_amt = float(ev_doc_amt.attributes.get("amount_eur", 0.0))
        if d_amt > 0:
            ratio_excess = min(1.0, max(0.0, (f_amt / d_amt - 1.15) / 3.0))

    early_policy = 0.0
    if ev_pol and not is_excluded_honest:
        days = ev_pol.attributes.get("days_since_inception")
        if isinstance(days, int) and 0 <= days <= 14:
            early_policy = round(1.0 - days / 15.0, 3)

    late_report = 0.0
    if ev_date and not is_excluded_honest:
        inc_dt = parse_iso_date(ev_date.attributes.get("incident_date"))
        dec_raw = ev_date.attributes.get("declared_at")
        dec_dt = parse_iso_date(str(dec_raw)[:10]) if dec_raw else None
        if inc_dt and dec_dt and (dec_dt - inc_dt).days > 15:
            late_report = min(1.0, (dec_dt - inc_dt).days / 60.0)

    return {
        "pre_incident_estimate": 1.0 if "pre_incident_estimate" in codes else 0.0,
        "amount_ratio_excess": round(ratio_excess, 4),
        "zone_contradiction": (
            1.0
            if codes & {"zone_mismatch_form_vs_image", "zone_mismatch_doc_vs_image"}
            else 0.0
        ),
        "severity_cost_mismatch": 1.0 if "severity_cost_mismatch" in codes else 0.0,
        "duplicate_image_phash": 1.0 if "duplicate_image_phash" in codes else 0.0,
        "exif_before_incident": 1.0 if "exif_before_incident" in codes else 0.0,
        "early_policy_claim": early_policy,
        "late_reporting_delay": round(late_report, 4),
    }


class CalibratedLogisticFraudScorer:
    """Pipeline-connected logistic scorer over the 8 EvidenceStore features with exact log-odds attributions."""

    def __init__(
        self,
        weights: dict[str, float] | None = None,
        intercept: float = -2.45,
    ) -> None:
        self.weights = weights or {
            "pre_incident_estimate": 2.65,
            "amount_ratio_excess": 2.30,
            "zone_contradiction": 2.10,
            "severity_cost_mismatch": 1.35,
            "duplicate_image_phash": 3.10,
            "exif_before_incident": 2.40,
            "early_policy_claim": 0.95,
            "late_reporting_delay": 0.85,
        }
        self.intercept = intercept

    def predict_proba_and_shap(self, features: dict[str, float]) -> tuple[float, dict[str, float]]:
        logit = self.intercept
        contribs: dict[str, float] = {}
        for name, val in features.items():
            c = self.weights.get(name, 0.0) * float(val)
            contribs[name] = round(c, 4)
            logit += c
        prob = 1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, logit))))
        return round(prob, 4), contribs


def evaluate_fraud(
    store: EvidenceStore,
    findings: list[ConsistencyFinding],
    scorer_mode: Literal["noisy_or", "calibrated_ml"] = "noisy_or",
    ml_scorer: CalibratedLogisticFraudScorer | None = None,
    review_threshold: float = 0.55,
) -> FraudEvaluation:
    """Compute explainable fraud risk score and signals strictly from EvidenceStore & consistency findings."""
    by_id = {ev.evidence_id: ev for ev in store.evidences}
    ev_conf = {ev.evidence_id: ev.confidence for ev in store.evidences}
    has_missing_mandatory = "ev-form-missing-attachments" in by_id or any(
        ev.attributes.get("usable") is False for ev in store.evidences
    )

    details: list[FraudSignalDetail] = []
    for f in findings:
        weight = _SIGNAL_WEIGHTS.get(f.code)
        if weight is None:
            continue
        confs = [ev_conf.get(eid, 0.9) for eid in f.evidence_ids] or [0.9]
        joint_conf = round(sum(confs) / len(confs), 3)
        contrib = round(weight * joint_conf, 3)
        details.append(
            FraudSignalDetail(
                signal_id=f.code,
                description=f.message,
                weight=weight,
                confidence=joint_conf,
                contribution=contrib,
                evidence_ids=f.evidence_ids,
            )
        )

    features = extract_fraud_features(store, findings)
    if features["early_policy_claim"] > 0 and "ev-policy-coverage" in by_id:
        c = round(0.25 * features["early_policy_claim"], 3)
        details.append(
            FraudSignalDetail(
                signal_id="early_policy_claim",
                description="Sinistre survenu tres peu de temps apres la prise d'effet de la police.",
                weight=0.25,
                confidence=round(features["early_policy_claim"], 3),
                contribution=c,
                evidence_ids=["ev-policy-coverage", "ev-form-incident-date"],
            )
        )

    if scorer_mode == "calibrated_ml":
        cal = ml_scorer or CalibratedLogisticFraudScorer()
        raw_score, _ = cal.predict_proba_and_shap(features)
    else:
        if not details:
            raw_score = 0.08
        else:
            survival = 1.0
            for d in details:
                survival *= 1.0 - d.contribution
            raw_score = round(min(0.99, max(0.08, 1.0 - survival)), 3)

    has_direct_forgery = any(
        d.signal_id in {"duplicate_image_phash", "pre_incident_estimate", "exif_before_incident"}
        for d in details
    )

    # Clause C-03: missing mandatory evidence without direct forgery -> fraud_risk is "unknown"
    if has_missing_mandatory and not has_direct_forgery:
        signals = [
            "Evaluation definitive du risque impossible : piece justificative obligatoire manquante ou inexploitable (Clause C-03)."
        ] + [d.description for d in details]
        return FraudEvaluation(
            section=FraudSection(score=round(min(0.35, raw_score), 3), signals=signals),
            risk_band="unknown",
            details=details,
            feature_vector=features,
        )

    if raw_score >= review_threshold:
        band: FraudRiskBand = "high"
    elif raw_score >= 0.30:
        band = "medium"
    else:
        band = "low"

    signal_texts = (
        [d.description for d in details]
        if details
        else ["Aucun indicateur de fraude materiel detecte sur les preuves structurees."]
    )
    return FraudEvaluation(
        section=FraudSection(score=round(raw_score, 3), signals=signal_texts),
        risk_band=band,
        details=details,
        feature_vector=features,
    )
