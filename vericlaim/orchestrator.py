"""Deterministic Pipeline Orchestrator enforcing the two-boundary EvidenceStore architecture."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Literal

from vericlaim.agents.audio_agent import run_audio_agent
from vericlaim.agents.base import AgentSpec, run_modal_agents
from vericlaim.agents.document_agent import run_document_agent
from vericlaim.agents.form_agent import run_form_agent
from vericlaim.agents.image_agent import run_image_agent
from vericlaim.agents.policy_loader import run_policy_loader
from vericlaim.arbiter import arbitrate
from vericlaim.consistency import audit_consistency
from vericlaim.fraud import CalibratedLogisticFraudScorer, evaluate_fraud
from vericlaim.intake import adapt_claim, load_policy_index
from vericlaim.ports import ExplanationGeneratorPort
from vericlaim.rag.contract_reasoner import ContractClause, parse_contract_markdown, run_contract_reasoner
from vericlaim.schemas import ErrorState, EvidenceItem, EvidenceStore, PipelineResult, TraceStep
from vericlaim.writer import render_decision_letter

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SCHEMA_PATH = REPO_ROOT / "contracts" / "evidence-store.schema.json"
DEFAULT_POLICIES_PATH = REPO_ROOT / "data" / "synthetic-dataset" / "policies.json"
DEFAULT_CONTRACT_PATH = REPO_ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
def _resolve_default_yolo_weights() -> Path:
    models_dir = REPO_ROOT / "models"
    for name in ("yolo26n_vehide_seg.pt", "yolo11n_vehide_seg.pt", "yolov8n_vehide_seg.pt", "best.pt"):
        cand = models_dir / name
        if cand.exists():
            return cand
    return models_dir / "yolov8n_vehide_seg.pt"


DEFAULT_YOLO_WEIGHTS = _resolve_default_yolo_weights()
DEFAULT_VEHICLE_GATE_WEIGHTS = REPO_ROOT / "models" / "yolo26n_coco_gate.pt"


def run_claim(
    raw_claim: dict[str, Any],
    base_dir: Path,
    *,
    policies_path: Path | None = DEFAULT_POLICIES_PATH,
    contract_path: Path | None = DEFAULT_CONTRACT_PATH,
    clauses_override: list[ContractClause] | None = None,
    schema_path: Path | None = DEFAULT_SCHEMA_PATH,
    known_phashes: dict[str, str] | None = None,
    yolo_weights_path: Path | None = DEFAULT_YOLO_WEIGHTS,
    vehicle_gate_weights_path: Path | None = DEFAULT_VEHICLE_GATE_WEIGHTS,
    vision_backend: str | None = None,
    fraud_scorer_mode: Literal["noisy_or", "calibrated_ml"] = "noisy_or",
    ml_scorer: CalibratedLogisticFraudScorer | None = None,
    fraud_threshold: float = 0.55,
    explainer: ExplanationGeneratorPort | None = None,
    source_name: str = "claim.json",
    allowed_root: Path | None = None,
) -> PipelineResult:
    """Execute the complete VeriClaim deterministic pipeline on a single claim."""
    t_pipeline = time.perf_counter()
    trace: list[TraceStep] = []
    accumulated_errors: list[ErrorState] = []

    # 1. Intake & Validation
    t0 = time.perf_counter()
    policy_index = load_policy_index(policies_path)
    claim = adapt_claim(
        raw_claim,
        base_dir=base_dir,
        policy_index=policy_index,
        allowed_root=allowed_root,
    )
    accumulated_errors.extend(claim.intake_errors)
    trace.append(
        TraceStep(
            step_name="intake_validation",
            duration_ms=round((time.perf_counter() - t0) * 1000, 3),
            status="degraded" if claim.intake_errors else "ok",
            error_states=list(claim.intake_errors),
            notes=list(claim.intake_notes),
        )
    )

    evidences: list[EvidenceItem] = []

    # 2. Modal Specialists (Boundary 1 — authorized raw-file access)
    # Each agent is isolated (a crash becomes `extraction_failed` and the claim continues; the
    # arbiter sends it to human review unless a contractual exclusion already applies) and the
    # agents run in parallel. Results are merged in this fixed order so the
    # EvidenceStore is identical to a sequential run. To add an agent, append an AgentSpec.
    resolved_vision = vision_backend or os.getenv("VERICLAIM_VISION", "auto")
    agent_specs = [
        AgentSpec("form_agent", lambda: (run_form_agent(claim, source_name=source_name), [])),
        AgentSpec("policy_loader", lambda: (run_policy_loader(claim), [])),
        AgentSpec(
            "image_agent",
            lambda: run_image_agent(
                claim.claim_id,
                claim.attachments,
                known_phashes=known_phashes,
                yolo_weights_path=yolo_weights_path,
                vision_backend=resolved_vision,
            vehicle_gate_weights_path=vehicle_gate_weights_path,
            ),
        ),
        AgentSpec("document_agent", lambda: run_document_agent(claim.attachments)),
        AgentSpec("audio_agent", lambda: run_audio_agent(claim.attachments)),
    ]
    for agent_run in run_modal_agents(agent_specs):
        evidences.extend(agent_run.evidences)
        for err in agent_run.errors:
            if err not in accumulated_errors:
                accumulated_errors.append(err)
        if agent_run.name == "image_agent" and agent_run.step is not None:
            # Surface silent vision fallbacks (missing YOLO / vehicle-gate weights) in the trace.
            reasons: set[str] = set()
            for ev in agent_run.evidences:
                for key in ("vision_fallback_reason", "vehicle_gate_skipped_reason"):
                    val = ev.attributes.get(key)
                    if val and val != "heuristic_backend_selected":
                        reasons.add(f"{key}={val}")
            agent_run.step.notes.extend(sorted(reasons))
        trace.append(agent_run.step)

    store = EvidenceStore(claim_id=claim.claim_id, domain="auto", evidences=evidences)

    # 3. Downstream Reasoners (Boundary 2 — strictly blind to raw files)
    t0 = time.perf_counter()
    clauses = (
        clauses_override
        if clauses_override is not None
        else (parse_contract_markdown(contract_path) if contract_path and contract_path.exists() else [])
    )
    clause_evs = run_contract_reasoner(store, clauses=clauses, top_k=max(5, len(clauses)))
    store.evidences.extend(clause_evs)
    trace.append(
        TraceStep(
            step_name="contract_reasoner_rag",
            duration_ms=round((time.perf_counter() - t0) * 1000, 3),
            produced_evidence_ids=[e.evidence_id for e in clause_evs],
        )
    )

    t0 = time.perf_counter()
    consistency_sec, findings = audit_consistency(store)
    store.consistency = consistency_sec
    trace.append(
        TraceStep(
            step_name="consistency_auditor",
            duration_ms=round((time.perf_counter() - t0) * 1000, 3),
            notes=[f"status={consistency_sec.status}", f"issues={len(consistency_sec.issues)}"],
        )
    )

    t0 = time.perf_counter()
    fraud_eval = evaluate_fraud(
        store,
        findings=findings,
        scorer_mode=fraud_scorer_mode,
        ml_scorer=ml_scorer,
        review_threshold=fraud_threshold,
    )
    store.fraud = fraud_eval.section
    trace.append(
        TraceStep(
            step_name="fraud_aggregator",
            duration_ms=round((time.perf_counter() - t0) * 1000, 3),
            notes=[f"score={fraud_eval.section.score}", f"risk_band={fraud_eval.risk_band}"],
        )
    )

    # Validate final EvidenceStore against contracts/evidence-store.schema.json
    if schema_path and schema_path.exists():
        store.validate_json_contract(schema_path)

    # 4. Blind Arbiter & Citation Validator
    t0 = time.perf_counter()
    decision, precond_met, regens = arbitrate(
        store,
        fraud_risk=fraud_eval.risk_band,
        fraud_details=fraud_eval.details,
        upstream_errors=accumulated_errors,
        explainer=explainer,
        fraud_threshold=fraud_threshold,
    )
    arb_errs = [
        e for e in decision.error_states if e in {ErrorState.CITATION_INVALID, ErrorState.MODEL_UNAVAILABLE}
    ]
    trace.append(
        TraceStep(
            step_name="blind_arbiter",
            duration_ms=round((time.perf_counter() - t0) * 1000, 3),
            status="degraded" if arb_errs else "ok",
            error_states=arb_errs,
            notes=[
                f"decision={decision.decision}",
                f"route={decision.route}",
                f"regenerations={regens}",
            ],
        )
    )

    letter_md = render_decision_letter(store, decision)
    total_ms = round((time.perf_counter() - t_pipeline) * 1000, 3)

    return PipelineResult(
        evidence_store=store,
        decision=decision,
        letter_markdown=letter_md,
        trace=trace,
        total_duration_ms=total_ms,
        citation_preconditions_met=precond_met,
        regenerations=regens,
    )
