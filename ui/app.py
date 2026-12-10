"""Streamlit Interactive Claim Inspector, Custom Upload Tester, Review Queue, and Eval Dashboard."""

from __future__ import annotations

import copy
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
from PIL import Image, ImageFilter
import streamlit as st

from vericlaim.arbiter import arbitrate
from vericlaim.orchestrator import DEFAULT_SCHEMA_PATH, REPO_ROOT, run_claim
from vericlaim.schemas import DecisionOutput, EvidenceStore, PipelineResult

st.set_page_config(page_title="VeriClaim — HackShield E2", layout="wide")


class HallucinatingDemoExplainer:
    def generate_explanation(
        self,
        store: EvidenceStore,
        draft_decision: DecisionOutput,
    ) -> tuple[str, list[str]]:
        return "Tentative d'hallucination LLM avec preuve inventee.", ["ev-invented-999", "C-99"]


def _load_starter_cases() -> dict[str, tuple[dict, Path]]:
    cases: dict[str, tuple[dict, Path]] = {}
    demo_file = REPO_ROOT / "data" / "sample-claim" / "claim.json"
    if demo_file.exists():
        cases["CLM-DEMO-001 (Sample FR — Collision couverte)"] = (
            json.loads(demo_file.read_text(encoding="utf-8")),
            demo_file.parent,
        )
    syn_file = REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"
    labels = {
        "CLM-SYN-001": "CLM-SYN-001 (Covered Collision — Auto 1550 EUR)",
        "CLM-SYN-002": "CLM-SYN-002 (Missing Estimate — Human Review C-03)",
        "CLM-SYN-003": "CLM-SYN-003 (Date & Amount Contradictions — Fraud Review C-04)",
        "CLM-SYN-004": "CLM-SYN-004 (Excluded Mechanical Failure — Not Covered C-02)",
    }
    if syn_file.exists():
        for rec in json.loads(syn_file.read_text(encoding="utf-8")):
            cid = rec["claim_id"]
            cases[labels.get(cid, cid)] = (rec, syn_file.parent)
    return cases


def _render_result_panel(result: PipelineResult, verify_blind: bool = True) -> None:
    dec = result.decision
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Decision", dec.decision.upper())
    m2.metric("Routage", dec.route)
    m3.metric("Score Fraude", f"{dec.fraud_score:.2f} ({dec.fraud_risk})")
    m4.metric("Montant Eligible", f"{dec.eligible_amount_eur:.0f} EUR")
    m5.metric("Latence", f"{result.total_duration_ms:.1f} ms")

    if dec.error_states:
        st.warning(
            "Etats d'erreur / garde-fous observes : "
            + ", ".join(f"`{e.value}`" for e in dec.error_states)
        )
    st.info(f"**Explication de l'arbitre :** {dec.explanation}")
    st.markdown(
        "**Citations verifiees (100% presentes dans l'EvidenceStore) :** "
        + ", ".join(f"`{c}`" for c in dec.citations)
    )

    if verify_blind:
        blind_dec, precond_ok, _ = arbitrate(result.evidence_store, fraud_risk=dec.fraud_risk)
        assert blind_dec.decision == dec.decision and blind_dec.route == dec.route
        st.success(
            f"Test Arbitre Aveugle : OK (decision identique '{blind_dec.decision}' / '{blind_dec.route}' "
            f"sans aucun acces fichier ; preconditions logiques = {precond_ok})."
        )

    sub1, sub2, sub3, sub4 = st.tabs(
        ["EvidenceStore JSON", "Signaux Fraude & Coherence", "Projet de Lettre", "Trace & Latences"]
    )
    with sub1:
        result.evidence_store.validate_json_contract(DEFAULT_SCHEMA_PATH)
        st.caption("Valide contre `contracts/evidence-store.schema.json` (^ev-[a-z0-9-]+$)")
        st.json(result.evidence_store.to_schema_dict())
    with sub2:
        st.markdown(f"**Statut de coherence :** `{result.evidence_store.consistency.status}`")
        for issue in result.evidence_store.consistency.issues:
            st.write(f"- {issue}")
        if dec.fraud_signal_details:
            st.markdown("**Decomposition explicable des signaux de risque :**")
            st.dataframe([d.model_dump() for d in dec.fraud_signal_details], use_container_width=True)
        else:
            st.write("Aucun signal de fraude materiel actif.")
    with sub3:
        st.markdown(result.letter_markdown)
    with sub4:
        st.dataframe([t.model_dump() for t in result.trace], use_container_width=True)


st.title("VeriClaim — Arbitrage Multimodal Explicable & Tracable")
st.caption(
    "HackShield E2 Prototype · Architecture a 2 frontieres (EvidenceStore JSON Schema + Arbitre Aveugle)"
)

tab_demo, tab_upload, tab_queue, tab_eval = st.tabs(
    [
        "1. Inspection & Demo Live",
        "2. Upload Dossier Custom",
        "3. File de Revue Humaine & Fraude",
        "4. Banc d'Evaluation & Ablations",
    ]
)

starter_cases = _load_starter_cases()

with tab_demo:
    col_cfg, col_res = st.columns([1, 2.1])
    with col_cfg:
        st.subheader("Dossier Entrant & Perturbations Live")
        selected_label = st.selectbox("Choisir un dossier de demonstration", list(starter_cases.keys()))
        scorer_choice = st.radio(
            "Mode de scoring fraude",
            ["noisy_or", "calibrated_ml"],
            horizontal=True,
        )
        st.markdown("**Tests de robustesse / perturbations en direct :**")
        perturb_drop_doc = st.checkbox("Supprimer le devis de reparation (piece manquante)")
        perturb_corrupt_pdf = st.checkbox("Injecter un PDF corrompu (invalid_input)")
        perturb_blur_img = st.checkbox("Injecter une photo floue (low_quality)")
        perturb_hallucination = st.checkbox("Simuler une citation LLM inventee (ev-invented-999)")
        verify_blind = st.checkbox("Prouver l'Arbitre Aveugle (re-executer sans fichiers bruts)", value=True)

        base_claim, base_dir = starter_cases[selected_label]
        working_claim = copy.deepcopy(base_claim)

    with tempfile.TemporaryDirectory() as tmp_str:
        tmp_dir = Path(tmp_str)
        if perturb_drop_doc:
            atts = working_claim.get("attachments", [])
            working_claim["attachments"] = [
                a
                for a in atts
                if "estimate" not in (a if isinstance(a, str) else a.get("path", ""))
            ]
        if perturb_corrupt_pdf:
            bad_pdf = tmp_dir / "corrupted-estimate.pdf"
            bad_pdf.write_bytes(b"NOT_A_VALID_PDF")
            working_claim["attachments"] = list(working_claim.get("attachments", [])) + [str(bad_pdf)]
        if perturb_blur_img:
            blur_png = tmp_dir / "blurry-damage.png"
            Image.fromarray(np.full((260, 360, 3), 125, dtype=np.uint8)).filter(
                ImageFilter.GaussianBlur(10)
            ).save(blur_png)
            working_claim["attachments"] = [str(blur_png)] + [
                a
                for a in working_claim.get("attachments", [])
                if "estimate" in (a if isinstance(a, str) else a.get("path", ""))
            ]

        explainer = HallucinatingDemoExplainer() if perturb_hallucination else None
        result = run_claim(
            working_claim,
            base_dir=base_dir,
            fraud_scorer_mode=scorer_choice,  # type: ignore[arg-type]
            explainer=explainer,
        )

    with col_cfg:
        st.json(working_claim, expanded=False)
    with col_res:
        _render_result_panel(result, verify_blind=verify_blind)

with tab_upload:
    st.subheader("Deposer un dossier sinistre personnalise (Formulaire + Photo + PDF/TXT)")
    with st.form("custom_claim_form"):
        c1, c2, c3 = st.columns(3)
        custom_id = c1.text_input("Claim ID", value="CLM-CUSTOM-001")
        custom_policy = c2.selectbox(
            "Police d'assurance",
            ["POL-SYN-AUTO-001", "POL-SYN-AUTO-002", "POL-SYN-AUTO-003", "POL-SYN-AUTO-004"],
        )
        custom_date = c3.date_input("Date du sinistre", value=date(2026, 11, 17))

        c4, c5 = st.columns([1, 2])
        custom_type = c4.selectbox("Type d'incident", ["collision", "mechanical_failure", "glass", "theft"])
        custom_amount = c5.number_input("Montant estime declare (EUR)", min_value=0, value=1850, step=50)
        custom_desc = st.text_area(
            "Description du sinistre (FR ou EN)",
            value="Choc lateral gauche sur la portiere avant gauche lors d'un stationnement.",
        )

        u1, u2 = st.columns(2)
        uploaded_images = u1.file_uploader(
            "Photos de dommages (PNG, JPG, SVG)",
            type=["png", "jpg", "jpeg", "webp", "svg"],
            accept_multiple_files=True,
        )
        uploaded_docs = u2.file_uploader(
            "Devis / Documents (PDF, TXT)",
            type=["pdf", "txt"],
            accept_multiple_files=True,
        )
        submitted = st.form_submit_button("Analyser le dossier avec VeriClaim")

    if submitted:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp_dir = Path(tmp_str)
            att_paths: list[str] = []
            for f in (uploaded_images or []) + (uploaded_docs or []):
                dst = tmp_dir / f.name
                dst.write_bytes(f.getvalue())
                att_paths.append(dst.name)

            custom_payload = {
                "claim_id": custom_id,
                "policy_id": custom_policy,
                "incident": {
                    "date": custom_date.isoformat(),
                    "type": custom_type,
                    "description": custom_desc,
                },
                "estimated_amount_eur": float(custom_amount),
                "attachments": att_paths,
                "reported_by": "policyholder",
            }
            custom_res = run_claim(custom_payload, base_dir=tmp_dir, source_name="custom-upload.json")
        _render_result_panel(custom_res, verify_blind=True)

with tab_queue:
    st.subheader("File de Revue Humaine & Investigation Fraude")
    queue_rows = []
    for _, (raw_c, b_dir) in starter_cases.items():
        r = run_claim(raw_c, base_dir=b_dir)
        if r.decision.needs_human_review:
            queue_rows.append(
                {
                    "claim_id": r.decision.claim_id,
                    "route": r.decision.route,
                    "fraud_risk": r.decision.fraud_risk,
                    "fraud_score": r.decision.fraud_score,
                    "clauses": ", ".join(r.decision.clause_citations),
                    "issues": " | ".join(r.evidence_store.consistency.issues) or r.decision.explanation,
                }
            )
    st.dataframe(queue_rows, use_container_width=True)
    st.caption(
        "Conformement aux Clauses C-03 et C-04, aucun dossier ambigu ou a score eleve n'est rejete "
        "automatiquement pour fraude : un gestionnaire humain statue avec les preuves citees."
    )

with tab_eval:
    st.subheader("Resultats sur le Split Gele Hidden-Test (N=140, Contrat Etendu C-01..C-10)")
    metrics_file = REPO_ROOT / "results" / "eval" / "metrics.json"
    if not metrics_file.exists():
        st.warning("Executez `python -m vericlaim eval` pour generer les metriques et graphiques.")
    else:
        metrics_data = json.loads(metrics_file.read_text(encoding="utf-8"))
        primary = metrics_data["hidden_test_primary"]
        k1, k2, k3, k4, k5, k6 = st.columns(6)
        k1.metric("Decision Accuracy", f"{primary['decision_accuracy']*100:.1f}%")
        k2.metric("Route Accuracy", f"{primary['route_accuracy']*100:.1f}%")
        k3.metric("Fraud F1", f"{primary['fraud_f1']:.3f}")
        k4.metric("Fraud PR-AUC", f"{primary['fraud_pr_auc']:.3f}")
        k5.metric("Valid Citations", f"{primary['citation_valid_rate']*100:.0f}%")
        k6.metric("Latency p95", f"{primary['latency_p95_ms']:.1f} ms")

        p_cm = REPO_ROOT / "results" / "eval" / "plots" / "confusion_matrices.png"
        p_pr = REPO_ROOT / "results" / "eval" / "plots" / "fraud_pr_threshold_curve.png"
        c_img1, c_img2 = st.columns(2)
        if p_cm.exists():
            c_img1.image(str(p_cm), caption="Matrices de confusion Decision & Routage")
        if p_pr.exists():
            c_img2.image(str(p_pr), caption="Courbe Precision-Rappel & Seuil Fraude")

        st.markdown("### Table d'Ablation (Hidden Test N=140)")
        abl_rows = []
        for mode_name, m in metrics_data["ablations"].items():
            abl_rows.append(
                {
                    "Configuration": mode_name,
                    "Decision Acc": m["decision_accuracy"],
                    "Macro-F1": m["decision_macro_f1"],
                    "Fraud F1": m["fraud_f1"],
                    "Fraud PR-AUC": m["fraud_pr_auc"],
                    "Human Review Rate": m["human_review_rate"],
                    "Valid Citations %": m["citation_valid_rate"] * 100,
                    "Rejected Hallucinations": m["citation_regenerations"],
                    "Mean Latency (ms)": m["latency_mean_ms"],
                    "Cost / Claim (EUR)": m["estimated_cost_eur_per_claim"],
                }
            )
        st.dataframe(abl_rows, use_container_width=True)
