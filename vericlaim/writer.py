"""Output Writer — generates traceable settlement/review letters and persists JSON artifacts."""

from __future__ import annotations

import json
from pathlib import Path

from vericlaim.schemas import DecisionOutput, EvidenceStore, PipelineResult


def render_decision_letter(store: EvidenceStore, decision: DecisionOutput) -> str:
    """Render a traceable draft letter citing exclusively validated EvidenceStore items."""
    by_id = {ev.evidence_id: ev for ev in store.evidences}
    lines = [
        f"# Projet de Notification — Dossier `{decision.claim_id}`",
        "",
        "**Emetteur :** VeriClaim Mutual (Prototype d'arbitrage assiste — Donnees synthetiques)",
        f"**Statut de couverture :** `{decision.decision}`",
        f"**Orientation (Routage) :** `{decision.route}`",
        f"**Niveau de risque fraude :** `{decision.fraud_risk}` (score : `{decision.fraud_score:.2f}`)",
        "",
        "## Synthese de l'examen",
        "",
        decision.explanation,
        "",
    ]

    if decision.decision == "covered" and decision.route == "automatic":
        lines.extend(
            [
                "## Proposition de reglement",
                "",
                f"- **Montant net eligible a indemnisation :** **{decision.eligible_amount_eur:.2f} EUR**",
                "",
            ]
        )
    elif decision.route in {"human_review", "fraud_review"}:
        lines.extend(
            [
                "## Prochaine etape (Humain dans la boucle)",
                "",
                "Votre dossier a ete oriente vers un gestionnaire specialise afin de verifier les "
                "elements ci-dessous. Aucune conclusion defavorable automatique n'est prononcee.",
                "",
            ]
        )

    lines.append("## Preuves et clauses contractuelles citees")
    lines.append("")
    for cid in decision.citations:
        if cid in by_id:
            ev = by_id[cid]
            lines.append(f"- `{cid}` (*{ev.source_type}*, `{ev.source_ref or 'n/a'}`) : {ev.claim}")
        else:
            lines.append(f"- Clause contractuelle `{cid}`")

    if store.consistency.issues:
        lines.extend(["", "## Observations de coherence inter-pieces", ""])
        for issue in store.consistency.issues:
            lines.append(f"- {issue}")

    return "\n".join(lines) + "\n"


def save_pipeline_outputs(result: PipelineResult, output_dir: Path) -> dict[str, Path]:
    """Write decision.json, evidence-store.json, trace.json, and letter.md into output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    cid = result.decision.claim_id

    decision_path = output_dir / f"{cid}-decision.json"
    store_path = output_dir / f"{cid}-evidence-store.json"
    trace_path = output_dir / f"{cid}-trace.json"
    letter_path = output_dir / f"{cid}-letter.md"

    decision_payload = {
        "claim_id": result.decision.claim_id,
        "decision": result.decision.decision,
        "coverage_decision": result.decision.coverage_decision,
        "route": result.decision.route,
        "fraud_risk": result.decision.fraud_risk,
        "fraud_score": result.decision.fraud_score,
        "fraud_signals": result.decision.fraud_signals,
        "eligible_amount_eur": result.decision.eligible_amount_eur,
        "citations": result.decision.citations,
        "evidence_ids": result.decision.evidence_ids,
        "clause_citations": result.decision.clause_citations,
        "confidence": result.decision.confidence,
        "needs_human_review": result.decision.needs_human_review,
        "error_states": [e.value for e in result.decision.error_states],
        "explanation": result.decision.explanation,
    }

    decision_path.write_text(
        json.dumps(decision_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    store_path.write_text(
        json.dumps(result.evidence_store.to_schema_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    trace_path.write_text(
        json.dumps([t.model_dump() for t in result.trace], indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    letter_path.write_text(result.letter_markdown, encoding="utf-8")

    return {
        "decision": decision_path,
        "evidence_store": store_path,
        "trace": trace_path,
        "letter": letter_path,
    }
