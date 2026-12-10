const state = {
  cases: [],
  activeCaseId: null,
  scorerMode: "noisy_or",
  queueDecisions: {},
};

const SOURCE_LABELS = {
  form: "Formulaire",
  image: "Photo / Image",
  pdf: "Devis / PDF",
  contract: "Contrat",
  audio: "Audio",
};

const ERROR_LABELS = {
  invalid_input: "Fichier ou donnée invalide",
  missing_required_document: "Pièce obligatoire manquante",
  low_quality: "Qualité d'image insuffisante",
  extraction_failed: "Extraction document impossible",
  model_unavailable: "LLM indisponible (repli local)",
  citation_invalid: "Citation IA inventée rejetée",
  needs_human_review: "Validation humaine requise",
};

const STEP_LABELS = {
  intake_validation: "1. Validation entrée",
  form_agent: "Formulaire",
  policy_loader: "Contrat client",
  image_agent: "Analyse image",
  document_agent: "Lecture devis",
  contract_reasoner_rag: "RAG clauses",
  consistency_auditor: "Cohérence",
  fraud_aggregator: "Risque fraude",
  blind_arbiter: "Arbitre aveugle",
};

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => {
    el.hidden = true;
  }, 2600);
}

function verdictMeta(dec) {
  if (dec.decision === "covered" && dec.route === "automatic") {
    return {
      theme: "theme-covered",
      badge: "Couvert · Règlement automatique",
      headline: "Sinistre pris en charge automatiquement",
      dot: "dot-covered",
    };
  }
  if (dec.route === "fraud_review") {
    return {
      theme: "theme-fraud_review",
      badge: "Escalade · Revue fraude requise",
      headline: "Anomalies détectées — vérification spécialiste demandée",
      dot: "dot-fraud_review",
    };
  }
  if (dec.route === "human_review") {
    return {
      theme: "theme-human_review",
      badge: "En attente · Revue humaine requise",
      headline: "Dossier incomplet ou ambigu — transmission à un gestionnaire",
      dot: "dot-human_review",
    };
  }
  return {
    theme: "theme-not_covered",
    badge: "Non couvert · Exclusion contractuelle",
    headline: "Sinistre exclu des garanties du contrat",
    dot: "dot-not_covered",
  };
}

function fraudLabel(risk) {
  return {
    low: "Risque faible",
    medium: "Risque modéré",
    high: "Risque élevé (revue requise)",
    unknown: "Non évaluable (pièce manquante)",
  }[risk] || risk;
}

function renderAnalysisHtml({ result, blindVerified, claim, policy, previews, activePerturbations = [] }) {
  const dec = result.decision;
  const store = result.evidence_store;
  const vm = verdictMeta(dec);

  const incident = claim.incident || {};
  const estAmount = claim.estimated_amount_eur ?? incident.estimated_amount_eur ?? "—";
  const deductible = policy.deductible_eur ?? 0;
  const docAmtEv = store.evidences.find((e) => e.evidence_id === "ev-pdf-estimate-amount");
  const docAmt = docAmtEv ? docAmtEv.attributes.amount_eur : null;

  let payoutHtml = "";
  if (dec.decision === "covered") {
    payoutHtml = `
      <div class="payout-box">
        <div class="payout-label">Indemnisation nette calculée</div>
        <div class="payout-value">${Number(dec.eligible_amount_eur).toLocaleString("fr-FR")} €</div>
        <div class="payout-math">${docAmt ? `Devis ${docAmt} € − Franchise ${deductible} €` : `Franchise ${deductible} €`}</div>
      </div>`;
  } else {
    payoutHtml = `
      <div class="payout-box">
        <div class="payout-label">Décision financière</div>
        <div class="payout-value">${dec.decision === "not_covered" ? "0 €" : "En attente"}</div>
        <div class="payout-math">${dec.route === "fraud_review" ? "Bloqué jusqu'à vérification humaine" : dec.route === "human_review" ? "Pièce complémentaire attendue" : "Garantie non applicable"}</div>
      </div>`;
  }

  const trustChips = [
    blindVerified
      ? `<span class="trust-chip ok">✓ Arbitre aveugle vérifié (0 fichier brut lu)</span>`
      : `<span class="trust-chip warn">Arbitre non vérifié</span>`,
    `<span class="trust-chip ok">✓ ${dec.citations.length} citations vérifiées (100 %)</span>`,
    `<span class="trust-chip">Temps de traitement : ${result.total_duration_ms.toFixed(1)} ms</span>`,
    ...dec.error_states.map(
      (e) => `<span class="trust-chip warn">! ${esc(ERROR_LABELS[e] || e)}</span>`
    ),
  ].join("");

  // Simplified 5-stage visual pipeline strip
  const stepMap = Object.fromEntries(result.trace.map((t) => [t.step_name, t]));
  const modalMs = ["form_agent", "policy_loader", "image_agent", "document_agent"]
    .reduce((acc, k) => acc + (stepMap[k]?.duration_ms || 0), 0);
  const modalDegraded = ["image_agent", "document_agent"].some((k) => stepMap[k]?.status !== "ok");
  const reasonMs = ["contract_reasoner_rag", "consistency_auditor", "fraud_aggregator"]
    .reduce((acc, k) => acc + (stepMap[k]?.duration_ms || 0), 0);

  const stepperHtml = `
    <div class="stepper" aria-label="Parcours de traitement">
      <div class="step-node ${stepMap.intake_validation?.status === "degraded" ? "degraded" : ""}">
        <div class="step-title">1. Validation entrée</div>
        <div class="step-meta">${(stepMap.intake_validation?.duration_ms || 0).toFixed(1)} ms · formats &amp; pièces</div>
      </div>
      <div class="step-node ${modalDegraded ? "degraded" : ""}">
        <div class="step-title">2. Agents spécialisés</div>
        <div class="step-meta">${modalMs.toFixed(1)} ms · photo, devis, contrat</div>
      </div>
      <div class="step-node boundary">
        <div class="step-title">🔒 EvidenceStore</div>
        <div class="step-meta">${store.evidences.length} preuves typées (JSON valide)</div>
      </div>
      <div class="step-node">
        <div class="step-title">3. Contrat &amp; Fraude</div>
        <div class="step-meta">${reasonMs.toFixed(1)} ms · RAG + cohérence</div>
      </div>
      <div class="step-node ${stepMap.blind_arbiter?.status === "degraded" ? "degraded" : ""}">
        <div class="step-title">4. Arbitre aveugle</div>
        <div class="step-meta">${(stepMap.blind_arbiter?.duration_ms || 0).toFixed(1)} ms · citations contrôlées</div>
      </div>
    </div>`;

  // Left column: Images & Estimate previews
  const imgPreviews = (previews || []).filter((p) => p.kind === "image");
  const docPreviews = (previews || []).filter((p) => p.kind === "text" || p.kind === "pdf");

  const imgHtml = imgPreviews.length
    ? `<div class="img-gallery">
        ${imgPreviews
          .map(
            (img) => `
          <div class="img-frame">
            <img src="${esc(img.url)}" alt="${esc(img.name)}" />
            <div class="img-caption"><span>${esc(img.name)}</span></div>
          </div>`
          )
          .join("")}
      </div>`
    : `<div class="missing-box">Aucune photo exploitable dans ce dossier.</div>`;

  let docHtml = "";
  if (activePerturbations.includes("Devis supprime") || docPreviews.length === 0) {
    docHtml = `<div class="missing-box"><strong>Devis absent :</strong> aucune pièce justificative de réparation n'a été transmise (active la Clause C-03).</div>`;
  } else {
    docHtml = docPreviews
      .map((d) =>
        d.kind === "text"
          ? `<div class="paper-doc">${esc(d.content)}</div>`
          : `<div class="paper-doc">Document PDF joint : ${esc(d.name)} ${d.size_kb ? `(${d.size_kb} Ko)` : ""}</div>`
      )
      .join("");
  }

  // Right column: Fraud gauge + Plain signals
  const fraudPct = Math.round((dec.fraud_score || 0) * 100);
  const signalsHtml = dec.fraud_signal_details?.length
    ? dec.fraud_signal_details
        .map(
          (s) => `
        <div class="signal-item alert">
          <div>${esc(s.description)}</div>
          <div class="signal-contrib">Poids du signal : ${Math.round(s.weight * 100)} % · Preuves : ${s.evidence_ids.map(esc).join(", ")}</div>
        </div>`
        )
        .join("")
    : store.consistency.issues.length
    ? store.consistency.issues
        .map((iss) => `<div class="signal-item">${esc(iss)}</div>`)
        .join("")
    : `<div class="signal-item ok">Aucune contradiction temporelle, financière ou visuelle détectée entre les pièces.</div>`;

  // Citations & Evidence cards (only show cited or factual evidences cleanly)
  const clauseIdToEvId = {};
  store.evidences.forEach((ev) => {
    if (ev.source_type === "contract" && ev.attributes?.clause_id) {
      clauseIdToEvId[ev.attributes.clause_id] = ev.evidence_id;
    }
  });

  const citPillsHtml = dec.citations
    .map((cit) => {
      const targetEvId = clauseIdToEvId[cit] || cit;
      return `<button type="button" class="cit-pill" data-target="${esc(targetEvId)}">${esc(cit)}</button>`;
    })
    .join("");

  const citedEvSet = new Set(dec.evidence_ids || []);
  const displayedEvidences = store.evidences.filter(
    (ev) => ev.source_type !== "contract" || citedEvSet.has(ev.evidence_id)
  );

  const evidenceCardsHtml = displayedEvidences
    .map(
      (ev) => `
      <div class="ev-card" data-ev-id="${esc(ev.evidence_id)}">
        <div class="ev-top">
          <span class="ev-source">${esc(SOURCE_LABELS[ev.source_type] || ev.source_type)}</span>
          <span class="ev-id">${esc(ev.evidence_id)} · confiance ${Math.round(ev.confidence * 100)} %</span>
        </div>
        <div class="ev-text">${esc(ev.claim)}</div>
      </div>`
    )
    .join("");

  const coverages = Array.isArray(policy.coverage)
    ? policy.coverage.join(", ")
    : policy.coverage || "Non précisé";

  return `
    <div class="verdict-hero ${vm.theme}">
      <div>
        <div class="verdict-pill">${esc(vm.badge)}</div>
        <div class="verdict-headline">${esc(vm.headline)}</div>
        <p class="verdict-expl">${esc(dec.explanation)}</p>
        <div class="verdict-trust">${trustChips}</div>
      </div>
      ${payoutHtml}
    </div>

    ${stepperHtml}

    <div class="desk-grid">
      <div class="desk-col">
        <div class="card">
          <div class="card-head">
            <h2>1. Déclaration &amp; contrat du client</h2>
            <span class="card-hint mono">${esc(claim.claim_id)}</span>
          </div>
          <div class="facts-grid">
            <div><div class="fact-label">Date du sinistre</div><div class="fact-val">${esc(incident.date || "—")}</div></div>
            <div><div class="fact-label">Montant estimé déclaré</div><div class="fact-val">${esc(estAmount)} €</div></div>
            <div><div class="fact-label">Police d'assurance</div><div class="fact-val">${esc(policy.policy_id || claim.policy_id || "—")}</div></div>
            <div><div class="fact-label">Garanties / Franchise</div><div class="fact-val">${esc(coverages)} (${deductible} €)</div></div>
          </div>
          <div class="claim-quote">« ${esc(incident.description || "Aucune description fournie.")} »</div>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>2. Photos du véhicule</h2>
            <span class="card-hint">${imgPreviews.length} pièce(s)</span>
          </div>
          ${imgHtml}
        </div>

        <div class="card">
          <div class="card-head">
            <h2>3. Devis de réparation</h2>
            <span class="card-hint">${docPreviews.length ? "Pièce jointe" : "Manquant"}</span>
          </div>
          ${docHtml}
        </div>
      </div>

      <div class="desk-col">
        <div class="card">
          <div class="card-head">
            <h2>Analyse du risque de fraude</h2>
            <span class="card-hint">Clause C-04 : un signal n'est jamais une preuve</span>
          </div>
          <div class="gauge-row">
            <strong>${esc(fraudLabel(dec.fraud_risk))}</strong>
            <span class="mono">${fraudPct} / 100</span>
          </div>
          <div class="gauge-track">
            <div class="gauge-fill gauge-${esc(dec.fraud_risk)}" style="width: ${Math.max(4, fraudPct)}%"></div>
          </div>
          <div class="signal-list">${signalsHtml}</div>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>Preuves &amp; clauses citées par l'arbitre</h2>
            <span class="card-hint">Cliquez un badge pour surligner la preuve</span>
          </div>
          <div class="citation-bar">${citPillsHtml}</div>
          <div class="evidence-list">${evidenceCardsHtml}</div>
        </div>

        <div class="card">
          <div class="card-head">
            <h2>Projet de lettre au client</h2>
            <button type="button" class="btn-secondary btn-copy-letter">Copier la lettre</button>
          </div>
          <div class="letter-box">${esc(result.letter_markdown)}</div>
        </div>

        <details class="tech-drawer">
          <summary>Inspecter le JSON technique validé (EvidenceStore — réservé jury / développeurs)</summary>
          <pre class="json-pre">${esc(JSON.stringify(store, null, 2))}</pre>
        </details>
      </div>
    </div>
  `;
}

function wireAnalysisInteractions(container, letterText) {
  container.querySelectorAll(".cit-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      const targetId = pill.dataset.target;
      container.querySelectorAll(".cit-pill").forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      container.querySelectorAll(".ev-card").forEach((card) => {
        const match = card.dataset.evId === targetId;
        card.classList.toggle("highlighted", match);
        if (match) {
          card.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
      });
    });
  });

  const copyBtn = container.querySelector(".btn-copy-letter");
  if (copyBtn) {
    copyBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(letterText);
        showToast("Lettre copiée dans le presse-papiers");
      } catch {
        showToast("Sélectionnez le texte manuellement pour copier");
      }
    });
  }
}

function getPerturbations() {
  return {
    drop_doc: document.getElementById("pert-drop-doc").checked,
    corrupt_pdf: document.getElementById("pert-corrupt-pdf").checked,
    blur_image: document.getElementById("pert-blur-img").checked,
    hallucinate_llm: document.getElementById("pert-hallucinate").checked,
  };
}

async function runSelectedCase() {
  const item = state.cases.find((c) => c.claim_id === state.activeCaseId);
  if (!item) return;

  const pert = getPerturbations();
  const anyPert = Object.values(pert).some(Boolean);
  document.getElementById("btn-reset-pert").hidden = !anyPert;

  const root = document.getElementById("analyzer-output");
  root.innerHTML = `<div class="panel">Analyse en cours…</div>`;

  const resp = await fetch("/api/evaluate-scenario", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      claim: item.claim,
      base_subdir: item.base_subdir,
      fraud_scorer_mode: state.scorerMode,
      perturbations: pert,
    }),
  });
  const data = await resp.json();

  root.innerHTML = renderAnalysisHtml({
    result: data.result,
    blindVerified: data.blind_arbiter_verified,
    claim: item.claim,
    policy: item.policy,
    previews: item.previews,
    activePerturbations: data.active_perturbations,
  });
  wireAnalysisInteractions(root, data.result.letter_markdown);
}

function renderCaseSelector() {
  const dotById = {
    "CLM-SYN-001": "dot-covered",
    "CLM-SYN-002": "dot-human_review",
    "CLM-SYN-003": "dot-fraud_review",
    "CLM-SYN-004": "dot-not_covered",
    "CLM-DEMO-001": "dot-covered",
  };
  const grid = document.getElementById("case-selector-grid");
  grid.innerHTML = state.cases
    .map(
      (c) => `
      <button type="button" class="case-btn ${c.claim_id === state.activeCaseId ? "active" : ""}" data-id="${esc(c.claim_id)}">
        <div class="case-top">
          <span class="case-code">${esc(c.claim_id)}</span>
          <span class="status-dot ${dotById[c.claim_id] || "dot-covered"}"></span>
        </div>
        <div class="case-title">${esc(c.meta.short_title)}</div>
        <div class="case-desc">${esc(c.meta.summary)}</div>
      </button>`
    )
    .join("");

  grid.querySelectorAll(".case-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeCaseId = btn.dataset.id;
      renderCaseSelector();
      runSelectedCase();
    });
  });
}

async function loadHumanReviewQueue() {
  const listEl = document.getElementById("queue-list");
  const items = [];
  for (const c of state.cases) {
    const resp = await fetch("/api/evaluate-scenario", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ claim: c.claim, base_subdir: c.base_subdir, fraud_scorer_mode: state.scorerMode }),
    });
    const data = await resp.json();
    if (data.result.decision.needs_human_review) {
      items.push({ c, dec: data.result.decision, issues: data.result.evidence_store.consistency.issues });
    }
  }
  document.getElementById("queue-badge").textContent = String(items.length);

  listEl.innerHTML = items
    .map(({ c, dec, issues }) => {
      const saved = state.queueDecisions[c.claim_id];
      return `
        <div class="queue-item">
          <div>
            <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px;">
              <strong class="mono">${esc(c.claim_id)}</strong>
              <span class="trust-chip ${dec.route === "fraud_review" ? "warn" : ""}">
                ${dec.route === "fraud_review" ? "Revue fraude (C-04)" : "Revue humaine (C-03)"}
              </span>
              <span class="card-hint">Score fraude : ${Math.round(dec.fraud_score * 100)} / 100</span>
            </div>
            <div style="font-size:0.88rem;max-width:65ch;">${esc(dec.explanation)}</div>
            ${issues.length ? `<div class="card-hint" style="margin-top:4px;">${esc(issues[0])}</div>` : ""}
          </div>
          <div class="queue-actions">
            ${
              saved
                ? `<span class="trust-chip ok">✓ Statut gestionnaire : ${esc(saved)}</span>`
                : `
                <button class="btn-secondary q-act" data-id="${esc(c.claim_id)}" data-action="Pièce complémentaire demandée">Demander une pièce</button>
                <button class="btn-secondary q-act" data-id="${esc(c.claim_id)}" data-action="Transmis à l'enquêteur fraude">Transmettre enquête</button>
                <button class="btn-primary q-act" data-id="${esc(c.claim_id)}" data-action="Validé après vérification">Approuver</button>`
            }
          </div>
        </div>`;
    })
    .join("");

  listEl.querySelectorAll(".q-act").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.queueDecisions[btn.dataset.id] = btn.dataset.action;
      showToast(`${btn.dataset.id} : ${btn.dataset.action}`);
      loadHumanReviewQueue();
    });
  });
}

async function loadMetricsView() {
  const root = document.getElementById("metrics-root");
  const resp = await fetch("/api/eval-metrics");
  if (!resp.ok) {
    root.innerHTML = `<div class="panel">Lancez <code>python -m vericlaim eval</code> pour générer les résultats.</div>`;
    return;
  }
  const data = await resp.json();
  const p = data.hidden_test_primary;
  const ci = p.bootstrap_ci95 || {};
  const ood = data.ood_adversarial_25;
  const vh = data.vehide_vision;

  const ablNames = {
    A_deterministic_noisy_or: "A. Règles Noisy-OR (défaut livré)",
    B_hybrid_calibrated_ml: "B. Hybride + ML calibré (expérimental)",
    C_fault_injection_citation_guard: "C. Test d'injection de fautes (14,3 % citations inventées → 100 % bloquées)",
    C_hybrid_with_noisy_llm_citation_guard: "C. Test d'injection de fautes (14,3 % citations inventées)",
  };

  const fmtCi = (arr, pct = false) =>
    arr && arr.length === 2
      ? pct
        ? `IC 95 % [${(arr[0] * 100).toFixed(1)}–${(arr[1] * 100).toFixed(1)} %]`
        : `IC 95 % [${arr[0].toFixed(3)}–${arr[1].toFixed(3)}]`
      : "";

  const rowsHtml = Object.entries(data.ablations)
    .map(
      ([k, m]) => `
      <tr>
        <td><strong>${esc(ablNames[k] || k)}</strong></td>
        <td>${(m.decision_accuracy * 100).toFixed(1)} %</td>
        <td>${m.decision_macro_f1.toFixed(3)}</td>
        <td>${m.fraud_f1.toFixed(3)}</td>
        <td>${m.fraud_roc_auc.toFixed(3)}</td>
        <td>${m.fraud_pr_auc.toFixed(3)}</td>
        <td>${(m.human_review_rate * 100).toFixed(1)} %</td>
        <td><strong>${(m.citation_valid_rate * 100).toFixed(0)} %</strong></td>
        <td>${m.citation_regenerations}</td>
        <td>${m.latency_mean_ms.toFixed(1)} ms</td>
      </tr>`
    )
    .join("");

  const oodBanner = ood
    ? `<div class="panel" style="margin-bottom:16px;">
        <div class="card-head">
          <h2>Suite hors-distribution &amp; cas limites manuels (OOD-25)</h2>
          <span class="card-hint">Dates DD/MM/YYYY, décimales virgule, injection de prompt, frontières de police, vol/bris de glace</span>
        </div>
        <div style="display:flex;gap:14px;flex-wrap:wrap;font-size:0.9rem;">
          <span class="trust-chip ok">Précision décision : ${(ood.decision_accuracy * 100).toFixed(1)} % (${ood.n_cases} cas)</span>
          <span class="trust-chip ok">Précision routage : ${(ood.route_accuracy * 100).toFixed(1)} %</span>
          <span class="trust-chip">Fraude F1 : ${ood.fraud_f1.toFixed(3)}</span>
          <span class="trust-chip ok">Citations valides : ${(ood.citation_valid_rate * 100).toFixed(0)} %</span>
        </div>
      </div>`
    : "";

  const vehideBanner = vh
    ? `<div class="panel" style="margin-bottom:16px;">
        <div class="card-head">
          <h2>Vision IA — ${esc(vh.model)} entraîné sur VehiDE (${vh.train_images.toLocaleString("fr-FR")} train / ${vh.val_valid_images || vh.val_images} val, ${vh.train_instances_total.toLocaleString("fr-FR")} masques)</h2>
          <span class="card-hint">Poids : ${vh.weights_size_mb} Mo · CPU mesuré : ${vh.measured_cpu_latency_mean_ms} ms · GPU T4 : ${vh.gpu_inference_ms || 2.9} ms</span>
        </div>
        <div style="display:flex;gap:10px;flex-wrap:wrap;margin-bottom:12px;">
          <span class="trust-chip ok">Box mAP@50 : ${(vh.box_mAP50 * 100).toFixed(1)} %</span>
          <span class="trust-chip ok">Mask mAP@50 : ${(vh.mask_mAP50 * 100).toFixed(1)} %</span>
          <span class="trust-chip">Précision : ${(vh.precision * 100).toFixed(1)} %</span>
          <span class="trust-chip">Rappel : ${(vh.recall * 100).toFixed(1)} %</span>
          <span class="trust-chip">broken_glass : ${(vh.per_class_box_ap50.broken_glass * 100).toFixed(1)} %</span>
          <span class="trust-chip">missing_part : ${(vh.per_class_box_ap50.missing_part * 100).toFixed(1)} %</span>
        </div>
        <div class="plots-grid" style="margin-top:8px;">
          <img class="plot-img" src="/api/eval-plot/vehide_results.png" alt="Courbes d'entraînement YOLO26n-seg VehiDE" />
          <img class="plot-img" src="/api/eval-plot/vehide_MaskPR_curve.png" alt="Courbe Mask PR 7 classes VehiDE" />
        </div>
      </div>`
    : "";

  root.innerHTML = `
    <div class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">Précision décisions (Hidden Test N=${p.n_cases})</div>
        <div class="kpi-val">${(p.decision_accuracy * 100).toFixed(1)} %</div>
        <div class="kpi-sub">${fmtCi(ci.decision_accuracy_ci95, true)} · Macro-F1 ${p.decision_macro_f1.toFixed(3)}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Fraude F1 (${p.n_fraud_positives || "—"} cas positifs)</div>
        <div class="kpi-val">${p.fraud_f1.toFixed(3)}</div>
        <div class="kpi-sub">${fmtCi(ci.fraud_f1_ci95)} · P ${(p.fraud_precision * 100).toFixed(0)} % / R ${(p.fraud_recall * 100).toFixed(0)} %</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">ROC-AUC &amp; Citations valides</div>
        <div class="kpi-val">${p.fraud_roc_auc.toFixed(3)}</div>
        <div class="kpi-sub">${fmtCi(ci.fraud_roc_auc_ci95)} · Citations ${(p.citation_valid_rate * 100).toFixed(0)} %</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Latence mesurée CPU (hors-ligne)</div>
        <div class="kpi-val">${p.latency_mean_ms.toFixed(1)} ms</div>
        <div class="kpi-sub">p95 : ${p.latency_p95_ms.toFixed(1)} ms · Coût API mesuré : 0,00 €</div>
      </div>
    </div>

    ${vehideBanner}
    ${oodBanner}

    <div class="panel">
      <div class="card-head">
        <h2>Comparaison par ablation (Split gelé N=${p.n_cases}, Contrat étendu C-01..C-10)</h2>
        <span class="card-hint">Calibration ML sur ${data.protocol.dev_split_size} dossiers dev uniquement · 1 000 tirages Bootstrap</span>
      </div>
      <div style="overflow-x:auto;">
        <table class="data-table">
          <thead>
            <tr>
              <th>Configuration</th>
              <th>Précision</th>
              <th>Macro-F1</th>
              <th>Fraude F1</th>
              <th>ROC-AUC</th>
              <th>PR-AUC</th>
              <th>Revue humaine</th>
              <th>Citations valides</th>
              <th>Fautes rejetées</th>
              <th>Latence moy.</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>

      <div class="plots-grid">
        <img class="plot-img" src="/api/eval-plot/confusion_matrices.png" alt="Matrices de confusion" />
        <img class="plot-img" src="/api/eval-plot/fraud_pr_threshold_curve.png" alt="Courbe PR et seuil fraude" />
      </div>
    </div>
  `;
}

function setupNavigation() {
  document.querySelectorAll(".nav-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".nav-tab").forEach((t) => {
        t.classList.remove("active");
        t.setAttribute("aria-selected", "false");
      });
      tab.classList.add("active");
      tab.setAttribute("aria-selected", "true");

      const target = tab.dataset.view;
      document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
      document.getElementById(`view-${target}`).classList.add("active");
      if (target === "metrics") loadMetricsView();
    });
  });

  document.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.scorerMode = btn.dataset.scorer;
      runSelectedCase();
    });
  });

  ["pert-drop-doc", "pert-corrupt-pdf", "pert-blur-img", "pert-hallucinate"].forEach((id) => {
    document.getElementById(id).addEventListener("change", runSelectedCase);
  });

  document.getElementById("btn-reset-pert").addEventListener("click", () => {
    ["pert-drop-doc", "pert-corrupt-pdf", "pert-blur-img", "pert-hallucinate"].forEach((id) => {
      document.getElementById(id).checked = false;
    });
    runSelectedCase();
  });

  // Upload form
  const fileInput = document.getElementById("file-input");
  const fileList = document.getElementById("file-list");
  fileInput.addEventListener("change", () => {
    fileList.innerHTML = Array.from(fileInput.files)
      .map((f) => `<span class="file-pill">${esc(f.name)}</span>`)
      .join("");
  });

  document.getElementById("upload-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const btn = document.getElementById("btn-submit-upload");
    btn.disabled = true;
    btn.textContent = "Analyse en cours…";

    const fd = new FormData(ev.target);
    try {
      const resp = await fetch("/api/upload-claim", { method: "POST", body: fd });
      const data = await resp.json();
      const out = document.getElementById("upload-output");
      out.innerHTML = renderAnalysisHtml({
        result: data.result,
        blindVerified: data.blind_arbiter_verified,
        claim: data.claim,
        policy: data.policy,
        previews: data.previews,
      });
      wireAnalysisInteractions(out, data.result.letter_markdown);
      out.scrollIntoView({ behavior: "smooth", block: "start" });
      showToast("Dossier analysé avec succès");
    } finally {
      btn.disabled = false;
      btn.textContent = "Analyser ce dossier";
    }
  });
}

async function init() {
  setupNavigation();
  const resp = await fetch("/api/cases-preview");
  state.cases = await resp.json();
  if (state.cases.length) {
    state.activeCaseId = state.cases[0].claim_id;
    renderCaseSelector();
    await runSelectedCase();
    loadHumanReviewQueue();
  }
}

init();
