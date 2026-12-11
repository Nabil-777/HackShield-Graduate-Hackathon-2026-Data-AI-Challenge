"""FastAPI Backend & WebApp Server for VeriClaim (API + Interactive InsurTech Workbench)."""

from __future__ import annotations

import base64
import copy
import json
import mimetypes
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageFilter
from pydantic import BaseModel, Field

from vericlaim.agents.document_agent import run_document_agent
from vericlaim.agents.image_agent import render_yolo_overlay_png
from vericlaim.arbiter import arbitrate
from vericlaim.counterfactual import compute_counterfactuals
from vericlaim.intake import parse_iso_date
from vericlaim.ontology import extract_zones
from vericlaim.orchestrator import (
    DEFAULT_VEHICLE_GATE_WEIGHTS,
    DEFAULT_YOLO_WEIGHTS,
    REPO_ROOT,
    run_claim,
)
from vericlaim.schemas import (
    AttachmentKind,
    CanonicalAttachment,
    DecisionOutput,
    EvidenceStore,
    PipelineResult,
)

WEB_DIR = REPO_ROOT / "web"

app = FastAPI(
    title="VeriClaim Arbitration API & Workbench",
    version="2.0.0",
    description="Explainable & Traceable Multimodal Automobile Claim Arbitrator (HackShield E2)",
)

if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


class HallucinatingDemoExplainer:
    """Deliberately emits an invented evidence ID so users can witness CitationValidator live."""

    def generate_explanation(
        self,
        store: EvidenceStore,
        draft_decision: DecisionOutput,
    ) -> tuple[str, list[str]]:
        return "Tentative d'hallucination LLM sur preuve inventee.", ["ev-invented-999", "C-99"]


class ClaimEvaluationRequest(BaseModel):
    claim: dict[str, Any]
    base_subdir: str = Field(
        default="data/synthetic-dataset",
        description="Relative workspace subdirectory used to resolve relative attachment paths.",
    )
    fraud_scorer_mode: str = Field(default="noisy_or", pattern="^(noisy_or|calibrated_ml)$")


class PerturbationOptions(BaseModel):
    drop_doc: bool = False
    corrupt_pdf: bool = False
    blur_image: bool = False
    hallucinate_llm: bool = False


class ScenarioRequest(BaseModel):
    claim: dict[str, Any]
    base_subdir: str = "data/synthetic-dataset"
    fraud_scorer_mode: str = Field(default="noisy_or", pattern="^(noisy_or|calibrated_ml)$")
    perturbations: PerturbationOptions = Field(default_factory=PerturbationOptions)


class ReviewDecisionRequest(BaseModel):
    claim_id: str = Field(min_length=1, max_length=120)
    action: str = Field(min_length=1, max_length=200)
    reviewer: str = Field(default="Gestionnaire AXA (demo)", max_length=120)
    route: str = Field(default="human_review", max_length=40)
    decision: str = Field(default="undetermined", max_length=40)
    fraud_score: float = Field(default=0.0, ge=0.0, le=1.0)
    notes: str = Field(default="", max_length=500)


# In-memory cross-claim anti-duplicate registries & human review audit log (keeps Git tree clean)
_SESSION_PHASHES: dict[str, str] = {}
_SESSION_DOC_HASHES: dict[str, str] = {}
_REVIEW_AUDIT_LOG: list[dict[str, Any]] = []


@app.exception_handler(Exception)
async def _unhandled_exception_handler(_: Request, __: Exception) -> JSONResponse:
    return JSONResponse(status_code=500, content={"error": "internal_server_error"})


def _safe_resolve_under(root: Path, rel_path: str) -> Path:
    candidate = (root / rel_path).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid relative path") from exc
    return candidate


def _load_policies_map() -> dict[str, dict[str, Any]]:
    pol_path = REPO_ROOT / "data" / "synthetic-dataset" / "policies.json"
    if not pol_path.exists():
        return {}
    return {p["policy_id"]: p for p in json.loads(pol_path.read_text(encoding="utf-8"))}


def _build_attachment_previews(raw_claim: dict[str, Any], base_dir: Path) -> list[dict[str, Any]]:
    data_root = (REPO_ROOT / "data").resolve()
    previews: list[dict[str, Any]] = []
    for entry in raw_claim.get("attachments", []):
        raw_p = entry if isinstance(entry, str) else entry.get("path", "")
        resolved = (base_dir / raw_p).resolve()
        if not resolved.exists() or not resolved.is_file():
            continue
        try:
            rel_data = resolved.relative_to(data_root).as_posix()
        except ValueError:
            continue
        ext = resolved.suffix.lower()
        if ext in {".svg", ".png", ".jpg", ".jpeg", ".webp"}:
            previews.append(
                {
                    "kind": "image",
                    "name": resolved.name,
                    "url": f"/api/attachment?rel={rel_data}",
                }
            )
        elif ext in {".txt", ".md"}:
            previews.append(
                {
                    "kind": "text",
                    "name": resolved.name,
                    "content": resolved.read_text(encoding="utf-8"),
                }
            )
        elif ext == ".pdf":
            previews.append(
                {
                    "kind": "pdf",
                    "name": resolved.name,
                    "url": f"/api/attachment?rel={rel_data}",
                }
            )
    return previews


@app.get("/", include_in_schema=False)
def serve_webapp() -> FileResponse:
    index_file = WEB_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="WebApp not found")
    return FileResponse(str(index_file))


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "vericlaim", "version": "2.0.0"}


@app.get("/official-cases")
def list_official_cases() -> list[dict[str, Any]]:
    syn_path = REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"
    demo_path = REPO_ROOT / "data" / "sample-claim" / "claim.json"
    out: list[dict[str, Any]] = []
    if demo_path.exists():
        out.append({"source": "data/sample-claim", "claim": json.loads(demo_path.read_text(encoding="utf-8"))})
    if syn_path.exists():
        for item in json.loads(syn_path.read_text(encoding="utf-8")):
            out.append({"source": "data/synthetic-dataset", "claim": item})
    return out


@app.get("/api/cases-preview")
def list_cases_with_previews() -> list[dict[str, Any]]:
    meta = {
        "CLM-SYN-001": {
            "short_title": "Collision couverte",
            "tag": "Cas normal",
            "summary": "Choc lateral au parking, photo et devis coherents (1 850 EUR).",
        },
        "CLM-SYN-002": {
            "short_title": "Devis manquant",
            "tag": "Revue humaine",
            "summary": "Impact avant declare (4 200 EUR) mais aucun devis joint.",
        },
        "CLM-SYN-003": {
            "short_title": "Suspicion d'anomalie",
            "tag": "Revue fraude",
            "summary": "Devis date 7 jours avant le sinistre et montant gonfle 5.3x.",
        },
        "CLM-SYN-004": {
            "short_title": "Panne moteur exclue",
            "tag": "Non couvert",
            "summary": "Panne mecanique sans collision sur contrat responsabilite civile.",
        },
        "CLM-DEMO-001": {
            "short_title": "Dossier complet (3 vues)",
            "tag": "Demo FR",
            "summary": "Dossier francais avec 3 angles photo + devis de reparation.",
        },
    }
    policies = _load_policies_map()
    ordered_ids = ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004", "CLM-DEMO-001"]
    raw_items = list_official_cases()
    by_id = {item["claim"]["claim_id"]: item for item in raw_items}

    enriched: list[dict[str, Any]] = []
    for cid in ordered_ids:
        item = by_id.get(cid)
        if not item:
            continue
        claim = item["claim"]
        base_dir = REPO_ROOT / item["source"]
        pol = claim.get("policy") or policies.get(claim.get("policy_id", ""), {})
        enriched.append(
            {
                "claim_id": cid,
                "base_subdir": item["source"],
                "meta": meta.get(cid, {"short_title": cid, "tag": "Sinistre", "summary": ""}),
                "claim": claim,
                "policy": pol,
                "previews": _build_attachment_previews(claim, base_dir),
            }
        )
    return enriched


@app.get("/api/attachment")
def get_attachment(rel: str = Query(...)) -> FileResponse:
    data_root = REPO_ROOT / "data"
    target = _safe_resolve_under(data_root, rel)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Attachment not found")
    media_type, _ = mimetypes.guess_type(str(target))
    return FileResponse(str(target), media_type=media_type or "application/octet-stream")


@app.post("/claims/evaluate", response_model=PipelineResult)
def evaluate_claim_endpoint(payload: ClaimEvaluationRequest) -> PipelineResult:
    candidate_dir = _safe_resolve_under(REPO_ROOT / "data", payload.base_subdir.removeprefix("data/"))
    if not candidate_dir.exists():
        raise HTTPException(status_code=400, detail="Invalid base_subdir")
    return run_claim(
        payload.claim,
        base_dir=candidate_dir,
        fraud_scorer_mode=payload.fraud_scorer_mode,  # type: ignore[arg-type]
        allowed_root=REPO_ROOT / "data",
    )


@app.post("/api/evaluate-scenario")
def evaluate_scenario_endpoint(payload: ScenarioRequest) -> dict[str, Any]:
    base_dir = _safe_resolve_under(REPO_ROOT, payload.base_subdir)
    if not base_dir.exists():
        raise HTTPException(status_code=400, detail="Invalid base_subdir")

    working_claim = copy.deepcopy(payload.claim)
    pert = payload.perturbations
    active_perturbations: list[str] = []

    with tempfile.TemporaryDirectory() as tmp_str:
        tmp_dir = Path(tmp_str)
        if pert.drop_doc:
            active_perturbations.append("Devis supprime")
            atts = working_claim.get("attachments", [])
            working_claim["attachments"] = [
                a
                for a in atts
                if "estimate" not in (a if isinstance(a, str) else a.get("path", ""))
            ]
        if pert.corrupt_pdf:
            active_perturbations.append("PDF corrompu injecte")
            bad_pdf = tmp_dir / "devis-corrompu.pdf"
            bad_pdf.write_bytes(b"CORRUPTED_NON_PDF_STREAM")
            working_claim["attachments"] = list(working_claim.get("attachments", [])) + [str(bad_pdf)]
        if pert.blur_image:
            active_perturbations.append("Photo floue injectee")
            blur_png = tmp_dir / "photo-floue.png"
            Image.fromarray(np.full((260, 360, 3), 125, dtype=np.uint8)).filter(
                ImageFilter.GaussianBlur(10)
            ).save(blur_png)
            working_claim["attachments"] = [str(blur_png)] + [
                a
                for a in working_claim.get("attachments", [])
                if "estimate" in (a if isinstance(a, str) else a.get("path", ""))
            ]

        explainer = HallucinatingDemoExplainer() if pert.hallucinate_llm else None
        if pert.hallucinate_llm:
            active_perturbations.append("Hallucination LLM simulee (ev-invented-999)")

        result = run_claim(
            working_claim,
            base_dir=base_dir,
            fraud_scorer_mode=payload.fraud_scorer_mode,  # type: ignore[arg-type]
            explainer=explainer,
        )

    # Live proof of Blind Arbiter: re-run strictly on EvidenceStore after temp files are gone
    blind_dec, precond_ok, _ = arbitrate(result.evidence_store, fraud_risk=result.decision.fraud_risk)
    blind_verified = (
        blind_dec.decision == result.decision.decision
        and blind_dec.route == result.decision.route
        and blind_dec.eligible_amount_eur == result.decision.eligible_amount_eur
    )

    return {
        "result": result.model_dump(),
        "blind_arbiter_verified": blind_verified,
        "citation_preconditions_met": precond_ok,
        "active_perturbations": active_perturbations,
        "counterfactuals": compute_counterfactuals(result.evidence_store, result.decision),
    }


_ZONE_LABELS_FR: dict[str, str] = {
    "front_bumper": "pare-chocs avant",
    "rear_bumper": "pare-chocs arriere",
    "windshield": "pare-brise avant",
    "front_left": "portiere avant gauche",
    "front_right": "portiere avant droite",
    "rear_left": "portiere arriere gauche",
    "rear_right": "portiere arriere droite",
    "left_side": "cote gauche",
    "right_side": "cote droit",
    "hood": "capot avant",
    "roof": "toit",
    "engine": "moteur",
}


@app.post("/api/extract-preview")
async def extract_preview_from_files(
    files: list[UploadFile] = File(default=[]),
) -> dict[str, Any]:
    """Auto-extract structured claim fields from uploaded repair estimate PDF/TXT (Boundary 1 helper)."""
    amount_eur: float | None = None
    estimate_date: str | None = None
    suggested_incident_date: str | None = None
    zones: list[str] = []
    source_file: str | None = None
    extraction_method: str | None = None
    img_zones: list[str] = []

    with tempfile.TemporaryDirectory() as tmp_str:
        tmp_dir = Path(tmp_str)
        doc_atts: list[CanonicalAttachment] = []
        for up in files:
            if not up.filename:
                continue
            safe_name = Path(up.filename).name
            content = await up.read()
            dst = tmp_dir / safe_name
            dst.write_bytes(content)
            ext = dst.suffix.lower()
            if ext in {".pdf", ".txt", ".md"}:
                if source_file is None:
                    source_file = safe_name
                doc_atts.append(
                    CanonicalAttachment(
                        raw_path=safe_name,
                        resolved_path=str(dst),
                        declared_kind=AttachmentKind.PDF,
                        exists=True,
                        size_bytes=len(content),
                    )
                )
            elif ext in {".png", ".jpg", ".jpeg", ".webp", ".svg"}:
                img_zones.extend(z.value for z in extract_zones(dst.stem))

        if doc_atts:
            doc_evs, _ = run_document_agent(doc_atts)
            for ev in doc_evs:
                if extraction_method is None and ev.attributes.get("extraction_method"):
                    extraction_method = str(ev.attributes["extraction_method"])
                if ev.evidence_id == "ev-pdf-estimate-amount" and ev.attributes.get("amount_eur") is not None:
                    amount_eur = float(ev.attributes["amount_eur"])
                elif ev.evidence_id == "ev-pdf-estimate-date" and ev.attributes.get("estimate_date"):
                    estimate_date = str(ev.attributes["estimate_date"])
                    parsed = parse_iso_date(estimate_date)
                    if parsed:
                        suggested_incident_date = (parsed - timedelta(days=1)).isoformat()
                elif ev.evidence_id == "ev-pdf-repair-zone":
                    zones = [str(z) for z in ev.attributes.get("zones", []) if z and z != "unknown"]

    merged_zones = zones or sorted(set(img_zones))
    incident_type = "mechanical_failure" if merged_zones == ["engine"] else "collision"
    if merged_zones:
        fr_parts = [_ZONE_LABELS_FR.get(z, z.replace("_", " ")) for z in merged_zones]
        if incident_type == "mechanical_failure":
            description = f"Panne mecanique detectee sur {', '.join(fr_parts)} (extrait du devis)."
        else:
            description = f"Dommages constates sur {', '.join(fr_parts)} suite a une collision (pre-rempli depuis le devis)."
    else:
        description = None

    extracted = any(v is not None for v in (amount_eur, estimate_date, description))
    return {
        "extracted": extracted,
        "source_file": source_file,
        "extraction_method": extraction_method,
        "estimated_amount_eur": amount_eur,
        "estimate_date": estimate_date,
        "suggested_incident_date": suggested_incident_date,
        "incident_type": incident_type,
        "zones": merged_zones,
        "description": description,
    }


@app.post("/api/upload-claim")
async def upload_custom_claim(
    claim_id: str = Form("CLM-CUSTOM-001"),
    policy_id: str = Form("POL-SYN-AUTO-001"),
    incident_date: str = Form("2026-11-17"),
    incident_type: str = Form("collision"),
    estimated_amount_eur: float = Form(1850.0),
    description: str = Form("Choc lateral sur la portiere avant gauche."),
    files: list[UploadFile] = File(default=[]),
) -> dict[str, Any]:
    previews: list[dict[str, Any]] = []
    saved_images: dict[str, Path] = {}
    resolved_claim_id = claim_id.strip() or "CLM-CUSTOM-001"
    with tempfile.TemporaryDirectory() as tmp_str:
        tmp_dir = Path(tmp_str)
        att_names: list[str] = []
        for up in files:
            if not up.filename:
                continue
            safe_name = Path(up.filename).name
            content = await up.read()
            dst = tmp_dir / safe_name
            dst.write_bytes(content)
            att_names.append(safe_name)

            ext = dst.suffix.lower()
            if ext in {".png", ".jpg", ".jpeg", ".webp", ".svg"}:
                mime = "image/svg+xml" if ext == ".svg" else (up.content_type or "image/png")
                b64 = base64.b64encode(content).decode("ascii")
                previews.append({"kind": "image", "name": safe_name, "url": f"data:{mime};base64,{b64}"})
                if ext != ".svg":
                    saved_images[safe_name] = dst
            elif ext in {".txt", ".md"}:
                previews.append({"kind": "text", "name": safe_name, "content": content.decode("utf-8", errors="replace")})
            elif ext in {".wav", ".mp3", ".ogg", ".m4a"}:
                previews.append({"kind": "audio", "name": safe_name, "size_kb": round(len(content) / 1024, 1)})
            else:
                previews.append({"kind": "pdf", "name": safe_name, "size_kb": round(len(content) / 1024, 1)})

        claim_payload = {
            "claim_id": resolved_claim_id,
            "policy_id": policy_id,
            "incident": {
                "date": incident_date,
                "type": incident_type,
                "description": description,
            },
            "estimated_amount_eur": float(estimated_amount_eur),
            "attachments": att_names,
            "reported_by": "policyholder",
        }
        result = run_claim(
            claim_payload,
            base_dir=tmp_dir,
            source_name="upload-form.json",
            known_phashes=_SESSION_PHASHES,
            allowed_root=tmp_dir,
        )

        # Render live YOLO26n-seg / Vehicle Gate overlay PNGs for uploaded raster photos
        ev_by_img_name: dict[str, dict[str, Any]] = {}
        for ev in result.evidence_store.evidences:
            if ev.source_type == "image" and ev.source_ref:
                img_fname = ev.source_ref.split("#", 1)[0]
                ev_by_img_name[img_fname] = ev.attributes

        for prev in previews:
            if prev.get("kind") != "image":
                continue
            img_path = saved_images.get(prev["name"])
            if not img_path:
                continue
            attrs = ev_by_img_name.get(prev["name"], {})
            mode = str(attrs.get("extraction_mode", ""))
            if mode in {"yolo_seg_vehide", "yolo_vehicle_gate"}:
                overlay_png, detections = render_yolo_overlay_png(
                    img_path,
                    DEFAULT_YOLO_WEIGHTS,
                    vehicle_gate_weights_path=DEFAULT_VEHICLE_GATE_WEIGHTS,
                    extraction_mode=mode,
                )
                if overlay_png:
                    prev["overlay_url"] = f"data:image/png;base64,{base64.b64encode(overlay_png).decode('ascii')}"
                    prev["detections"] = detections
                    prev["overlay_mode"] = mode

    # Advisory cross-claim duplicate estimate SHA-256 check (does not alter official decisions)
    reused_doc_claim: str | None = None
    for ev in result.evidence_store.evidences:
        doc_sha = ev.attributes.get("doc_sha256")
        if isinstance(doc_sha, str):
            prev_cid = _SESSION_DOC_HASHES.get(doc_sha)
            if prev_cid and prev_cid != resolved_claim_id:
                reused_doc_claim = prev_cid
            _SESSION_DOC_HASHES.setdefault(doc_sha, resolved_claim_id)

    blind_dec, precond_ok, _ = arbitrate(result.evidence_store, fraud_risk=result.decision.fraud_risk)
    return {
        "result": result.model_dump(),
        "blind_arbiter_verified": blind_dec.decision == result.decision.decision,
        "citation_preconditions_met": precond_ok,
        "previews": previews,
        "policy": _load_policies_map().get(policy_id, {}),
        "claim": claim_payload,
        "counterfactuals": compute_counterfactuals(result.evidence_store, result.decision),
        "reused_document_of_claim_id": reused_doc_claim,
        "session_memory": {
            "remembered_photos": len(_SESSION_PHASHES),
            "remembered_documents": len(_SESSION_DOC_HASHES),
        },
    }


@app.get("/api/session/status")
def get_session_status() -> dict[str, Any]:
    return {
        "remembered_photos": len(_SESSION_PHASHES),
        "remembered_documents": len(_SESSION_DOC_HASHES),
        "audit_decisions_count": len(_REVIEW_AUDIT_LOG),
    }


@app.post("/api/session/reset-memory")
def reset_session_memory() -> dict[str, Any]:
    _SESSION_PHASHES.clear()
    _SESSION_DOC_HASHES.clear()
    return {"status": "cleared", "remembered_photos": 0, "remembered_documents": 0}


@app.post("/api/review-decision")
def record_review_decision(payload: ReviewDecisionRequest) -> dict[str, Any]:
    entry = {
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        **payload.model_dump(),
    }
    _REVIEW_AUDIT_LOG.append(entry)
    return {"status": "recorded", "entry": entry, "total_entries": len(_REVIEW_AUDIT_LOG)}


@app.get("/api/review-decisions")
def list_review_decisions() -> dict[str, Any]:
    latest_by_claim: dict[str, dict[str, Any]] = {}
    for entry in _REVIEW_AUDIT_LOG:
        latest_by_claim[entry["claim_id"]] = entry
    return {"entries": list(_REVIEW_AUDIT_LOG), "latest_by_claim": latest_by_claim}


@app.get("/api/audit-log/export", response_class=PlainTextResponse)
def export_review_audit_log() -> PlainTextResponse:
    body = "\n".join(json.dumps(e, ensure_ascii=False) for e in _REVIEW_AUDIT_LOG)
    if body:
        body += "\n"
    return PlainTextResponse(
        content=body,
        media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="vericlaim-review-audit.jsonl"'},
    )


@app.get("/api/eval-metrics")
def get_eval_metrics() -> dict[str, Any]:
    metrics_file = REPO_ROOT / "results" / "eval" / "metrics.json"
    if not metrics_file.exists():
        raise HTTPException(status_code=404, detail="Run python -m vericlaim eval first")
    payload = json.loads(metrics_file.read_text(encoding="utf-8"))
    vehide_file = REPO_ROOT / "models" / "vehide_metrics.json"
    if vehide_file.exists():
        payload["vehide_vision"] = json.loads(vehide_file.read_text(encoding="utf-8"))
    sens_file = REPO_ROOT / "results" / "eval" / "sensitivity.json"
    if sens_file.exists():
        payload["sensitivity"] = json.loads(sens_file.read_text(encoding="utf-8"))
    return payload


@app.get("/api/eval-score-distribution")
def get_eval_score_distribution() -> dict[str, Any]:
    dist_file = REPO_ROOT / "results" / "eval" / "fraud_score_distribution.json"
    if not dist_file.exists():
        raise HTTPException(status_code=404, detail="Run python -m vericlaim eval first")
    return json.loads(dist_file.read_text(encoding="utf-8"))


@app.get("/api/eval-plot/{plot_name}")
def get_eval_plot(plot_name: str) -> FileResponse:
    plots_dir = REPO_ROOT / "results" / "eval" / "plots"
    target = _safe_resolve_under(plots_dir, plot_name)
    if not target.exists():
        raise HTTPException(status_code=404, detail="Plot not found")
    return FileResponse(str(target), media_type="image/png")


@app.get("/api/report-pdf")
def get_report_pdf() -> FileResponse:
    pdf_path = REPO_ROOT / "report" / "VeriClaim_HackShield_E2_Report.pdf"
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail="PDF report not generated")
    return FileResponse(
        str(pdf_path),
        media_type="application/pdf",
        filename="VeriClaim_HackShield_E2_Report.pdf",
    )
