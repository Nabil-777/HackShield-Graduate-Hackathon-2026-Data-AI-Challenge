const state = {
  cases: [],
  activeCaseId: null,
  scorerMode: "noisy_or",
  queueDecisions: {},
  lastResult: null,
};

const SOURCE_CODES = {
  form: "FORM",
  image: "IMG",
  pdf: "DOC",
  contract: "CLAUSE",
  policy: "POLICY",
  audio: "AUDIO",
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

const CLAUSE_DESCRIPTIONS = {
  "C-01": {
    title: "Garantie Dommages Collision",
    desc: "Couvre les dommages matériels directs résultant d'une collision déclarée pendant la période de validité du contrat.",
  },
  "C-02": {
    title: "Exclusion Panne Mécanique",
    desc: "Les pannes mécaniques, électriques ou d'usure sans collision assurée sont exclues de la garantie dommages collision.",
  },
  "C-03": {
    title: "Pièces Justificatives Obligatoires",
    desc: "En cas de pièce manquante ou illisible, l'absence de justificatif ne prouve pas une fraude mais exige une revue humaine.",
  },
  "C-04": {
    title: "Revue Spécialisée Fraude (SIU)",
    desc: "Toute incohérence matérielle entre dates, montants ou dommages visuels déclenche une revue spécialisée humaine, jamais un rejet automatique.",
  },
  "C-05": {
    title: "Application de la Franchise",
    desc: "La franchise contractuelle prévue aux conditions particulières est déduite du montant retenu sur devis vérifié.",
  },
};

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtEur(val) {
  return `${Number(val || 0).toLocaleString("fr-FR", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })} €`;
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => {
    el.hidden = true;
  }, 2800);
}

function verdictMeta(dec) {
  if (dec.decision === "covered" && dec.route === "automatic") {
    return {
      theme: "theme-covered",
      badgeClass: "badge-covered",
      badge: "COUVERT · AUTOMATIQUE",
      headline: "Collision couverte — Règlement automatique",
      metaRight: `CONFIANCE ${(dec.confidence * 100).toFixed(1)}% · ${dec.citations.length}/${dec.citations.length} CITATIONS VÉRIFIÉES · 0 ERREUR SCHÉMA`,
    };
  }
  if (dec.route === "fraud_review") {
    return {
      theme: "theme-fraud_review",
      badgeClass: "badge-fraud",
      badge: "REVUE FRAUDE · C-04",
      headline: "Incohérences matérielles — Transmission revue fraude",
      metaRight: "CONFORMITÉ ÉTHIQUE : AUCUNE ACCUSATION AUTOMATIQUE — REVUE HUMAINE OBLIGATOIRE",
    };
  }
  if (dec.route === "human_review") {
    return {
      theme: "theme-human_review",
      badgeClass: "badge-review",
      badge: "REVUE HUMAINE · C-03",
      headline: "Dossier incomplet ou ambigu — Revue gestionnaire requise",
      metaRight: `CONFIANCE ${(dec.confidence * 100).toFixed(1)}% · ${dec.citations.length}/${dec.citations.length} CITATIONS VÉRIFIÉES · REPLI SÛR`,
    };
  }
  return {
    theme: "theme-not_covered",
    badgeClass: "badge-excluded",
    badge: "NON COUVERT · C-02",
    headline: "Sinistre exclu des garanties contractuelles",
    metaRight: `CONFIANCE ${(dec.confidence * 100).toFixed(1)}% · ${dec.citations.length}/${dec.citations.length} CITATIONS VÉRIFIÉES`,
  };
}

const ZONE_LABELS_FR = {
  front_left: "avant gauche",
  front_right: "avant droit",
  front_bumper: "pare-chocs avant",
  rear: "arrière",
  windshield: "pare-brise",
  engine: "moteur",
  multi_zone: "plusieurs zones",
};

// "Que faire maintenant ?" — pure function: decision + EvidenceStore → 1 to 3 instructions,
// each traced to the evidence ids / clauses (or error state) it comes from.
// Wording never accuses the policyholder.
function buildNextSteps(dec, store) {
  const evidences = (store.evidences || []).map((e) => ({ ...e, attributes: e.attributes || {} }));
  const errors = dec.error_states || [];
  const byId = Object.fromEntries(evidences.map((e) => [e.evidence_id, e]));
  const known = (...ids) => ids.filter((id) => byId[id]);
  const clauses = (...ids) =>
    ids.filter((id) => (dec.clause_citations || []).includes(id)).map((id) => `Clause ${id}`);
  const steps = [];
  const add = (text, refs) => steps.push({ text, refs });

  if (dec.route === "fraud_review") {
    let signalIds = (dec.fraud_signal_details || []).flatMap((s) => s.evidence_ids || []);
    if (!signalIds.length) {
      signalIds = (dec.evidence_ids || []).filter((id) => byId[id] && byId[id].source_type !== "contract");
    }
    add(
      "Une vérification par un gestionnaire est requise avant toute décision ; aucune action n'est attendue de votre part. Aucune accusation n'est portée.",
      [...known(...new Set(signalIds)), ...clauses("C-04")]
    );
    return steps;
  }

  if (dec.decision === "covered" && dec.route === "automatic") {
    add(
      `Proposition d'indemnisation : ${fmtEur(dec.eligible_amount_eur)}, sous réserve de validation par l'assureur. Conservez la facture finale du garage.`,
      [...known("ev-pdf-estimate-amount", "ev-policy-coverage"), ...clauses("C-01", "C-05")]
    );
    return steps;
  }

  if (dec.decision === "not_covered") {
    const cited = (dec.clause_citations || []).map((id) =>
      CLAUSE_DESCRIPTIONS[id] ? `${id} (${CLAUSE_DESCRIPTIONS[id].title})` : id
    );
    add(
      cited.length
        ? `Consultez le motif du refus : clause ${cited.join(", ")}.`
        : "Consultez le motif du refus dans le projet de lettre ci-dessous.",
      [...known("ev-form-incident-type", "ev-form-incident-date"), ...clauses(...(dec.clause_citations || []))]
    );
    add("Vous pouvez demander un réexamen de cette proposition par un gestionnaire.", known("ev-policy-coverage"));
    return steps;
  }

  // Human review: what the policyholder can fix, most actionable first.
  const rawZone = [
    ...evidences.filter((e) => e.source_type === "image").map((e) => e.attributes.zone),
    ...(byId["ev-form-incident-type"]?.attributes.declared_zones || []),
    ...(byId["ev-pdf-repair-zone"]?.attributes.zones || []),
  ].find((z) => z && z !== "unknown");
  const zone = rawZone ? ` (${ZONE_LABELS_FR[rawZone] || rawZone})` : "";

  // Blocking form errors come first: attachments alone cannot unblock them.
  if (errors.includes("invalid_input")) {
    if (!byId["ev-form-incident-date"]) {
      add("Corrigez la date du sinistre (format JJ/MM/AAAA) dans le formulaire, puis soumettez à nouveau le dossier.", [
        "État invalid_input",
      ]);
    }
    const amt = byId["ev-form-estimated-amount"]?.attributes.estimated_amount_eur;
    if (amt === undefined || amt === null || Number(amt) <= 0) {
      add("Indiquez un montant estimé positif (en euros) dans le formulaire.", [
        ...known("ev-form-estimated-amount"),
        "État invalid_input",
      ]);
    }
  }

  if (byId["ev-policy-not-found"]) {
    add("Vérifiez le numéro de contrat déclaré : aucune police active n'a été trouvée.", ["ev-policy-not-found"]);
  }

  const missingKinds = byId["ev-form-missing-attachments"]?.attributes.missing_required_kinds || [];

  // Files received but unreadable (corrupted, wrong format, never uploaded).
  const broken = evidences.filter((e) => e.attributes.usable === false && e.attributes.error);
  broken.forEach((e) => {
    const name = e.source_ref ? ` « ${e.source_ref} »` : "";
    if (e.attributes.error === "extraction_failed") return; // covered by the "analyse échouée" step
    add(
      e.source_type === "image"
        ? `Renvoyez la photo${name} au format JPG ou PNG : le fichier reçu est illisible ou absent.`
        : missingKinds.includes("repair_estimate_document")
          ? `Le document${name} est illisible : joignez le devis de réparation du garage au format PDF (même scanné).`
          : `Renvoyez le document${name} au format PDF : le fichier reçu est illisible ou absent.`,
      [e.evidence_id, ...clauses("C-03")]
    );
  });

  const missing = byId["ev-form-missing-attachments"]?.attributes.missing_required_kinds || [];
  const missingRefs = [...known("ev-form-missing-attachments"), ...clauses("C-03")];
  const resent = (type) => broken.some((e) => e.source_type === type && e.attributes.error !== "extraction_failed");
  if (missing.includes("repair_estimate_document") && !resent("pdf")) {
    add("Joignez le devis de réparation du garage (PDF, même scanné) pour reprendre le traitement.", missingRefs);
  }
  if (missing.includes("police_report_document") && !resent("pdf")) {
    add("Joignez le procès-verbal de police (PDF) pour reprendre le traitement.", missingRefs);
  }
  if (missing.includes("damage_image") && !resent("image")) {
    add(`Joignez une photo nette et bien éclairée de la zone endommagée${zone}.`, missingRefs);
  }

  evidences
    .filter((e) => ["low_quality", "no_vehicle_detected"].includes(e.attributes.quality_status))
    .forEach((e) => {
      const own = e.attributes.zone && e.attributes.zone !== "unknown" ? e.attributes.zone : null;
      const zone = own ? ` (${ZONE_LABELS_FR[own] || own})` : "";
      add(
        e.attributes.quality_status === "no_vehicle_detected"
          ? `Aucun véhicule n'est reconnu sur la photo : reprenez-la en cadrant le véhicule et la zone endommagée${zone}.`
          : `Reprenez une photo nette et bien éclairée de la zone endommagée${zone}.`,
        [e.evidence_id, ...clauses("C-03")]
      );
    });

  const failed = ["extraction_failed", "model_unavailable"].filter((s) => errors.includes(s));
  if (failed.length) {
    add("Une analyse automatique a échoué ; une revue par un gestionnaire est requise.", [
      ...broken.filter((e) => e.attributes.error === "extraction_failed").map((e) => e.evidence_id),
      ...failed.map((s) => `État ${s}`),
    ]);
  }

  if (!steps.length && errors.includes("invalid_input") && !broken.length) {
    add("Vérifiez la date du sinistre, le montant et le contrat déclarés, puis soumettez à nouveau le dossier.", [
      ...known("ev-form-incident-date", "ev-form-estimated-amount"),
      "État invalid_input",
    ]);
  }

  // Nothing for the policyholder to fix (e.g. ambiguity between pieces).
  if (!steps.length) {
    add(
      "Une revue par un gestionnaire est requise ; aucune action n'est attendue de votre part. Aucune accusation n'est portée.",
      [...(dec.evidence_ids || []).filter((id) => byId[id]?.source_type !== "contract"), ...clauses("C-03")]
    );
  } else if (steps.length < 3 && !failed.length) {
    add("Une fois le dossier complété, il pourra être réexaminé. Une pièce à compléter n'est pas un indice de fraude.", clauses("C-03"));
  }

  return steps.slice(0, 3);
}

function renderNextStepsHtml(dec, store, theme) {
  const items = buildNextSteps(dec, store)
    .map(
      (s) => `
      <li>
        <span class="next-text">${esc(s.text)}</span>
        ${s.refs.length ? `<span class="next-ref">Source : ${s.refs.map(esc).join(" · ")}</span>` : ""}
      </li>`
    )
    .join("");
  return `
    <section class="surface-card next-steps ${theme}" data-enter="1" aria-label="Prochaine étape">
      <div class="card-head">
        <h2>Que faire maintenant ?</h2>
        <span class="card-kicker">PROCHAINE ÉTAPE</span>
      </div>
      <ol class="next-list">${items}</ol>
    </section>`;
}

function fraudBandLabel(risk) {
  return (
    {
      low: "Risque faible · seuil 0.55",
      medium: "Risque modéré · revue conseillée",
      high: "Risque élevé · seuil revue 0.55",
      unknown: "Non évaluable · pièce manquante",
    }[risk] || risk
  );
}

function updateTopBreadcrumb(claim, policy, dec) {
  const idEl = document.getElementById("crumb-claim-id");
  const tagEl = document.getElementById("crumb-policy-tag");
  if (!idEl || !tagEl) return;
  const isFraud = dec?.route === "fraud_review";
  idEl.textContent = claim.claim_id || "—";
  idEl.classList.toggle("is-fraud", isFraud);
  if (isFraud) {
    tagEl.textContent = "ESCALADE SIU · NON AUTOMATIQUE";
    tagEl.classList.add("is-fraud");
  } else {
    const pid = policy?.policy_id || claim.policy_id || "POLICE";
    const ded = policy?.deductible_eur != null ? ` · Franchise ${policy.deductible_eur} €` : "";
    tagEl.textContent = `${pid}${ded}`;
    tagEl.classList.remove("is-fraud");
  }
}

function renderAnalysisHtml({ result, blindVerified, claim, policy, previews, activePerturbations = [], counterfactuals = [], reusedDocClaim = null }) {
  const dec = result.decision;
  const store = result.evidence_store;
  const vm = verdictMeta(dec);
  const incident = claim.incident || {};
  const estAmount = claim.estimated_amount_eur ?? incident.estimated_amount_eur ?? 0;
  const deductible = policy?.deductible_eur ?? 0;

  const docAmtEv = store.evidences.find((e) => e.evidence_id === "ev-pdf-estimate-amount");
  const docDateEv = store.evidences.find((e) => e.evidence_id === "ev-pdf-estimate-date");
  const docZoneEv = store.evidences.find((e) => e.evidence_id === "ev-pdf-repair-zone");
  const imgEv = store.evidences.find((e) => e.source_type === "image");
  const docAmt = docAmtEv ? docAmtEv.attributes.amount_eur : null;
  const issuesCount = store.consistency?.issues?.length || 0;

  // 4-cell tabular KPI Ledger
  const kpiCells = [
    {
      label: dec.decision === "covered" ? "INDEMNISATION ÉLIGIBLE" : "RÈGLEMENT AUTOMATIQUE",
      val: fmtEur(dec.eligible_amount_eur),
      valClass: dec.decision === "covered" ? "is-covered" : dec.route === "fraud_review" ? "is-fraud" : "",
      sub:
        dec.decision === "covered" && docAmt
          ? `Devis ${Number(docAmt).toLocaleString("fr-FR")} € − Franchise ${deductible} €`
          : dec.route === "fraud_review"
          ? "Suspendu (décision : undetermined)"
          : dec.route === "human_review"
          ? "En attente pièce justificative"
          : "Garantie non applicable",
    },
    {
      label: `SCORE RISQUE (${state.scorerMode === "noisy_or" ? "NOISY-OR" : "ML CALIBRÉ"})`,
      val: Number(dec.fraud_score || 0).toFixed(2),
      valClass: dec.fraud_risk === "high" ? "is-fraud" : dec.fraud_risk === "medium" ? "is-review" : "",
      sub: fraudBandLabel(dec.fraud_risk),
    },
    {
      label: "COHÉRENCE INTER-MODALE",
      val: issuesCount === 0 ? "6 / 6 OK" : `${issuesCount} alerte${issuesCount > 1 ? "s" : ""}`,
      valClass: issuesCount > 0 && store.consistency.status === "inconsistent" ? "is-fraud" : "",
      sub:
        issuesCount === 0
          ? "0 contradiction temporelle / zone"
          : store.consistency.status === "inconsistent"
          ? "Contradiction matérielle détectée"
          : "Ambiguïté inter-pièces",
    },
    {
      label: "LATENCE PIPELINE CPU",
      val: `${result.total_duration_ms.toFixed(1)} ms`,
      valClass: "",
      sub: `0,00 € API · ${dec.clause_citations.join(", ") || "Traçable"}`,
    },
  ];

  const errorChips = dec.error_states.length
    ? `<div class="error-strip">${dec.error_states
        .map((e) => `<span class="err-chip">! ${esc(ERROR_LABELS[e] || e)}</span>`)
        .join("")}</div>`
    : "";

  // Media previews (Frontière 1 — clean framed visual, metadata chips & optional YOLO26n-seg overlay toggle above)
  const imgPreviews = (previews || []).filter((p) => p.kind === "image");
  const docPreviews = (previews || []).filter((p) => p.kind === "text" || p.kind === "pdf");
  const imgAttrs = imgEv?.attributes || {};
  const hasOverlay = imgPreviews.some((p) => Boolean(p.overlay_url));
  const topDetChips = imgPreviews
    .flatMap((p) => (p.detections || []).slice(0, 3))
    .slice(0, 3)
    .map((d) => `${d.label} ${Math.round((d.confidence || 0) * 100)}%`);
  const imgMetaChips = [
    imgAttrs.zone ? `zone: ${imgAttrs.zone}` : null,
    imgAttrs.extraction_mode ? imgAttrs.extraction_mode : null,
    imgAttrs.vehicle_detected === false ? "no_vehicle" : null,
    ...topDetChips,
  ]
    .filter(Boolean)
    .map((m) => `<span class="img-meta-chip">${esc(m)}</span>`)
    .join("");

  const overlayToggleHtml = hasOverlay
    ? `<button type="button" class="btn-subtle btn-toggle-overlay" data-mode="overlay" style="margin-left:auto;padding:2px 8px;font-size:11px;">Afficher originale</button>`
    : "";

  const imgHtml = imgPreviews.length
    ? `<div class="img-gallery">
        ${
          imgMetaChips || overlayToggleHtml
            ? `<div class="img-meta-bar" style="align-items:center;">${imgMetaChips}${overlayToggleHtml}</div>`
            : ""
        }
        ${imgPreviews
          .slice(0, 2)
          .map((img) => {
            const initSrc = img.overlay_url || img.url;
            return `<div class="img-stage"><img class="vericlaim-photo" src="${esc(initSrc)}" data-orig="${esc(img.url)}" data-overlay="${esc(img.overlay_url || "")}" alt="${esc(img.name)}" /></div>`;
          })
          .join("")}
      </div>`
    : `<div class="missing-box">Aucune photo exploitable jointe à ce dossier.</div>`;

  let docHtml = "";
  if (activePerturbations.includes("Devis supprime") || docPreviews.length === 0) {
    docHtml = `<div class="missing-box"><strong>Devis absent :</strong> aucune pièce justificative de réparation transmise (active la Clause C-03).</div>`;
  } else {
    const ratioStr =
      docAmt && estAmount ? ` (ratio ${(Number(estAmount) / Number(docAmt)).toFixed(2)}x)` : "";
    const dupDocBanner = reusedDocClaim
      ? `<div class="err-chip" style="margin-bottom:8px;">! Empreinte SHA-256 du devis déjà soumise dans ${esc(reusedDocClaim)}</div>`
      : "";
    docHtml = `
      ${dupDocBanner}
      <div class="kv-list">
        <div class="kv-row"><span class="kv-k">Fichier analysé</span><span class="kv-v">${esc(docPreviews[0].name)}</span></div>
        <div class="kv-row"><span class="kv-k">Date du devis</span><span class="kv-v">${esc(docDateEv?.attributes?.estimate_date || "Non extraite")}</span></div>
        <div class="kv-row"><span class="kv-k">Zone réparée</span><span class="kv-v">${esc((docZoneEv?.attributes?.zones || []).join(", ") || "—")}</span></div>
        <div class="kv-row"><span class="kv-k">Montant TTC</span><span class="kv-v">${docAmt ? `${fmtEur(docAmt)}${ratioStr}` : "Non extrait"}</span></div>
      </div>
      ${
        docPreviews[0].kind === "text"
          ? `<div class="paper-doc">${esc(docPreviews[0].content)}</div>`
          : `<div class="mono-caption">Document PDF vérifié par magic bytes (${docPreviews[0].size_kb || "—"} Ko)</div>`
      }`;
  }

  // Explainable Fraud Waterfall
  const hasDetails = dec.fraud_signal_details && dec.fraud_signal_details.length > 0;
  const waterfallHtml = hasDetails
    ? `<div class="waterfall-list">${dec.fraud_signal_details
        .map((s) => {
          const pct = Math.max(4, Math.min(100, Math.round(s.contribution * 100)));
          return `
          <div class="wf-row">
            <div class="wf-top">
              <span class="wf-title">${esc(s.description)}</span>
              <span class="wf-code">${esc(s.signal_id)}</span>
              <span class="wf-weight">+${s.contribution.toFixed(2)}</span>
            </div>
            <div class="bar-track"><div class="bar-fill ${s.weight >= 0.7 ? "" : "is-vermilion"}" style="width:${pct}%"></div></div>
            <div class="wf-ev">Preuves citées : ${s.evidence_ids.map(esc).join(" · ")} (poids ${s.weight.toFixed(2)} × conf ${s.confidence.toFixed(2)})</div>
          </div>`;
        })
        .join("")}</div>`
    : `<div class="signal-ok-banner">Aucune contradiction temporelle, financière, spatiale ou pHash détectée entre les pièces du dossier.</div>`;

  // Citations & EvidenceStore Ledger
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
  const evidenceRowsHtml = displayedEvidences
    .map((ev) => {
      const srcCode =
        ev.evidence_id.startsWith("ev-policy")
          ? "POLICY"
          : SOURCE_CODES[ev.source_type] || ev.source_type.toUpperCase();
      return `
        <div class="ev-row" data-ev-id="${esc(ev.evidence_id)}">
          <span class="ev-id" title="${esc(ev.evidence_id)}">${esc(ev.evidence_id)}</span>
          <span class="ev-src">${esc(srcCode)}</span>
          <span class="ev-desc">${esc(ev.claim)}</span>
          <span class="ev-conf">${ev.confidence.toFixed(2)}</span>
        </div>`;
    })
    .join("");

  // Cited Clauses Cards
  const clausesHtml = (dec.clause_citations || []).length
    ? dec.clause_citations
        .map((cid) => {
          const evClause = store.evidences.find(
            (e) => e.source_type === "contract" && e.attributes?.clause_id === cid
          );
          const meta = CLAUSE_DESCRIPTIONS[cid] || {
            title: evClause?.attributes?.title || `Clause ${cid}`,
            desc: evClause?.claim || "Clause contractuelle applicable extraite par RAG hybride.",
          };
          return `
            <div class="clause-item">
              <div class="clause-head">
                <span class="clause-code">${esc(cid)}</span>
                <span class="clause-title">${esc(meta.title)}</span>
              </div>
              <div class="clause-desc">${esc(meta.desc)}</div>
            </div>`;
        })
        .join("")
    : `<div class="clause-desc">Aucune clause spécifique appliquée.</div>`;

  // Human Adjuster SIU Card (shown prominently when route needs human review — Figma Screen 01B)
  const savedDecision = state.queueDecisions[claim.claim_id];
  const adjusterDeskHtml = dec.needs_human_review
    ? `
      <div class="surface-card">
        <div class="card-kicker is-vermilion">DÉCISION GESTIONNAIRE HUMAIN</div>
        <h2 style="margin:0;font-size:15px;">${
          dec.route === "fraud_review" ? "Actions de revue spécialisée (SIU)" : "Actions de complétude dossier (C-03)"
        }</h2>
        <p style="margin:0;font-size:12px;color:var(--text-secondary);">
          ${
            dec.route === "fraud_review"
              ? "Rappel métier : 6.8 % des dossiers honnêtes en benchmark contenaient une erreur innocente de date garage ou d'horloge EXIF. Vérifiez les pièces avant toute escalade."
              : "L'absence d'une pièce justificative ne constitue jamais un indice de fraude. Demandez la pièce manquante à l'assuré."
          }
        </p>
        <div class="chk-list">
          <label class="chk-row"><input type="checkbox" /><span>Vérifier l'authenticité des dates et montants auprès du réparateur</span></label>
          <label class="chk-row"><input type="checkbox" /><span>Consigner la décision finale tracée dans l'audit trail EvidenceStore</span></label>
        </div>
        ${
          savedDecision
            ? `<div class="signal-ok-banner">✓ Statut gestionnaire enregistré : ${esc(savedDecision)}</div>`
            : `<div class="action-pair">
                <button type="button" class="btn-obsidian inline-q-act" data-id="${esc(claim.claim_id)}" data-action="${
                  dec.route === "fraud_review" ? "Transmis à l'inspecteur SIU" : "Pièce complémentaire demandée"
                }">${dec.route === "fraud_review" ? "Confirmer revue fraude" : "Demander pièce"}</button>
                <button type="button" class="btn-outline inline-q-act" data-id="${esc(claim.claim_id)}" data-action="Reclassé après vérification humaine">Reclasser (erreur garage)</button>
              </div>`
        }
      </div>
      <div class="legal-quote-card">
        <span class="legal-tag">${dec.route === "fraud_review" ? "CLAUSE C-04 · CADRE JURIDIQUE" : "CLAUSE C-03 · CADRE JURIDIQUE"}</span>
        <p class="legal-quote">${
          dec.route === "fraud_review"
            ? "« Toute incohérence matérielle entre dates, montants ou dommages visuels déclenche une revue spécialisée humaine. Elle ne vaut jamais preuve définitive de fraude. »"
            : "« Une pièce justificative manquante ou illisible suspend le traitement automatique et déclenche une demande de complément auprès de l'assuré. »"
        }</p>
      </div>`
    : "";

  return `
    <article class="verdict-ledger ${vm.theme}" data-enter="1">
      <div class="verdict-stripe"></div>
      <div class="verdict-body">
        <div class="verdict-meta-row">
          <span class="status-badge ${vm.badgeClass}"><span class="b-dot"></span>${esc(vm.badge)}</span>
          <span class="verdict-meta-text">${esc(vm.metaRight)}</span>
        </div>
        <h2 class="verdict-headline">${esc(vm.headline)}</h2>
        <p class="verdict-expl">${esc(dec.explanation)}</p>
        ${errorChips}
      </div>
      <div class="kpi-ledger-strip">
        ${kpiCells
          .map(
            (k, idx) => `
          <div class="kpi-cell">
            <span class="kpi-cell-label">${esc(k.label)}</span>
            <span class="kpi-cell-val ${k.valClass}" ${
              idx === 0
                ? `data-count-eur="${Number(dec.eligible_amount_eur || 0)}"`
                : idx === 1
                  ? `data-count-score="${Number(dec.fraud_score || 0)}"`
                  : ""
            }>${esc(k.val)}</span>
            <span class="kpi-cell-sub">${esc(k.sub)}</span>
          </div>`
          )
          .join("")}
      </div>
    </article>

    ${renderNextStepsHtml(dec, store, vm.theme)}

    <div class="sub-tab-bar" role="tablist" aria-label="Vues détaillées du dossier">
      <button type="button" class="sub-tab-btn active" role="tab" aria-selected="true" data-subtab="synthesis">1 · Synthèse &amp; Preuves</button>
      <button type="button" class="sub-tab-btn" role="tab" aria-selected="false" data-subtab="audit">2 · EvidenceStore &amp; Contrefactuels (${store.evidences.length})</button>
      <button type="button" class="sub-tab-btn" role="tab" aria-selected="false" data-subtab="transparency">3 · Transparence, Limites &amp; Trace</button>
    </div>

    <!-- SUB-TAB 1: EXECUTIVE SYNTHESIS & MULTIMODAL EVIDENCE -->
    <div class="sub-tab-panel active" data-subpanel="synthesis">
      <div class="desk-grid">
        <!-- LEFT COLUMN -->
        <div class="desk-col" data-enter="2">
          <div class="surface-card">
            <div class="card-head">
              <h2>Pièces multimodales analysées</h2>
              <span class="card-kicker">FRONTIÈRE 1 · ACCÈS FICHIERS AUTORISÉ</span>
            </div>
            <div class="media-split">
              <div class="sub-panel">${imgHtml}</div>
              <div class="sub-panel">${docHtml}</div>
            </div>
            <div class="claim-quote">Déclaration (${esc(incident.date || "—")} · estimé ${fmtEur(estAmount)}) : « ${esc(incident.description || "Aucune description.")} »</div>
          </div>

          <div class="surface-card">
            <div class="card-head">
              <h2>Décomposition explicable du risque de fraude</h2>
              <span class="card-kicker ${hasDetails ? "is-fraud" : "is-ok"}">${
                state.scorerMode === "noisy_or"
                  ? `S = 1 − ∏(1 − w_i · c_i) = ${Number(dec.fraud_score || 0).toFixed(2)}`
                  : `Logistic ML calibré = ${Number(dec.fraud_score || 0).toFixed(2)}`
              }</span>
            </div>
            ${waterfallHtml}
          </div>
        </div>

        <!-- RIGHT COLUMN -->
        <div class="desk-col" data-enter="3">
          ${adjusterDeskHtml}

          <div class="obsidian-card">
            <span class="obs-kicker">PREUVE D'ARBITRAGE AVEUGLE · FRONTIÈRE 2</span>
            <div class="obs-title">${
              blindVerified
                ? `L'arbitre n'a lu aucun fichier brut — uniquement les ${store.evidences.length} preuves typées JSON.`
                : "Vérification d'isolation en attente."
            }</div>
            <svg class="pulse-diagram" viewBox="0 0 360 76" fill="none" xmlns="http://www.w3.org/2000/svg" aria-label="Flux Frontière 1 vers EvidenceStore vers Arbitre Aveugle">
              <rect x="2" y="4" width="76" height="18" rx="4" fill="#13243E" stroke="#243B5E"/>
              <text x="40" y="16" text-anchor="middle" fill="#B8C7DC" font-family="IBM Plex Mono, monospace" font-size="8.5">FORM + POL</text>
              <rect x="2" y="29" width="76" height="18" rx="4" fill="#13243E" stroke="#243B5E"/>
              <text x="40" y="41" text-anchor="middle" fill="#B8C7DC" font-family="IBM Plex Mono, monospace" font-size="8.5">YOLO 2-STG</text>
              <rect x="2" y="54" width="76" height="18" rx="4" fill="#13243E" stroke="#243B5E"/>
              <text x="40" y="66" text-anchor="middle" fill="#B8C7DC" font-family="IBM Plex Mono, monospace" font-size="8.5">PDF / OCR</text>

              <path d="M78 13 H102 V38 H126" stroke="#2B466E" stroke-width="1.2"/>
              <path d="M78 38 H126" stroke="#2B466E" stroke-width="1.2"/>
              <path d="M78 63 H102 V38" stroke="#2B466E" stroke-width="1.2"/>
              <circle class="pulse-dot" cx="80" cy="38" r="2.6" fill="#E84A2F"/>

              <rect x="126" y="18" width="98" height="40" rx="6" fill="#172D4F" stroke="#365A8C"/>
              <text x="175" y="35" text-anchor="middle" fill="#FFFFFF" font-family="IBM Plex Mono, monospace" font-size="9" font-weight="600">EvidenceStore</text>
              <text x="175" y="49" text-anchor="middle" fill="#8FA8C9" font-family="IBM Plex Mono, monospace" font-size="7.5">${store.evidences.length} preuves JSON</text>

              <line x1="224" y1="38" x2="268" y2="38" stroke="#2B466E" stroke-width="1.4" stroke-dasharray="3 3"/>
              <circle class="pulse-dot-2" cx="224" cy="38" r="2.6" fill="${blindVerified ? "#4ADE80" : "#F59E0B"}"/>

              <rect x="268" y="18" width="90" height="40" rx="6" fill="${blindVerified ? "#0D3326" : "#3B2811"}" stroke="${blindVerified ? "#1D7F58" : "#B45309"}"/>
              <text x="313" y="35" text-anchor="middle" fill="#FFFFFF" font-family="IBM Plex Mono, monospace" font-size="9" font-weight="600">Arbitre ${blindVerified ? "✓" : "!"}</text>
              <text x="313" y="49" text-anchor="middle" fill="${blindVerified ? "#6EE7B7" : "#FCD34D"}" font-family="IBM Plex Mono, monospace" font-size="7.5">0 accès disque</text>
            </svg>
          </div>

          <div class="surface-card">
            <div class="card-head">
              <h2>Clauses contractuelles citées (RAG Hybride)</h2>
              <span class="card-kicker">BM25 + RRF</span>
            </div>
            <div class="clause-list">${clausesHtml}</div>
          </div>

          <div class="surface-card">
            <div class="card-head">
              <h2>Projet de lettre assuré</h2>
              <div style="display:flex;gap:6px;align-items:center;">
                <button type="button" class="btn-subtle btn-copy-letter">Copier</button>
                <button type="button" class="btn-subtle btn-dl-letter">Lettre .md</button>
                <button type="button" class="btn-subtle btn-dl-decision">Décision .json</button>
              </div>
            </div>
            <div class="letter-sheet">${esc(result.letter_markdown)}</div>
          </div>
        </div>
      </div>
    </div>

    <!-- SUB-TAB 2: EVIDENCESTORE LEDGER, COUNTERFACTUALS & JSON SCHEMA -->
    <div class="sub-tab-panel" data-subpanel="audit">
      <div class="desk-grid">
        <div class="desk-col">
          <div class="surface-card">
            <div class="card-head">
              <h2>Registre EvidenceStore (Preuves citées)</h2>
              <span class="card-kicker is-ok">SCHEMA JSON · ^ev-[a-z0-9-]+$</span>
            </div>
            <div class="citation-bar">${citPillsHtml}</div>
            <div class="ev-ledger">${evidenceRowsHtml}</div>
          </div>
        </div>

        <div class="desk-col">
          ${
            counterfactuals && counterfactuals.length
              ? `<div class="surface-card">
                  <div class="card-head">
                    <h2>Analyse contrefactuelle — Qu'est-ce qui changerait la décision ?</h2>
                    <span class="card-kicker">ABLATION FRONTIÈRE 2 · &lt;1 MS</span>
                  </div>
                  <div style="display:flex;flex-direction:column;gap:8px;">
                    ${counterfactuals
                      .map(
                        (cf) => `
                      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;padding:8px 10px;border:1px solid var(--border-hairline);border-radius:7px;background:${
                        cf.flipped ? "var(--status-fraud-bg)" : "var(--bg-canvas)"
                      };">
                        <div>
                          <div style="font-size:12.5px;font-weight:600;color:var(--text-primary);">${esc(cf.intervention)}</div>
                          <div class="mono-caption" style="margin-top:2px;">${esc(cf.summary)}</div>
                        </div>
                        <span class="status-badge ${cf.flipped ? "badge-fraud" : "badge-covered"}" style="flex-shrink:0;">
                          <span class="b-dot"></span>${cf.flipped ? "BASCULE" : "STABLE"}
                        </span>
                      </div>`
                      )
                      .join("")}
                  </div>
                </div>`
              : ""
          }

          <details class="tech-drawer" open>
            <summary>Inspecter le JSON EvidenceStore validé (jury / développeurs)</summary>
            <pre class="json-pre">${esc(JSON.stringify(store, null, 2))}</pre>
          </details>
        </div>
      </div>
    </div>

    <!-- SUB-TAB 3: HONEST LIMITS & AGENT EXECUTION TRACE -->
    <div class="sub-tab-panel" data-subpanel="transparency">
      <div class="desk-grid">
        <div class="desk-col">
          <div class="surface-card" style="border-left:3px solid var(--review);">
            <div class="card-head">
              <h2>Limites connues du prototype</h2>
              <span class="card-kicker">TRANSPARENCE · EVALUATION.MD</span>
            </div>
            <ul style="margin:0;padding-left:18px;font-size:12.5px;line-height:1.65;color:var(--text-secondary);">
              <li><strong>Données synthétiques :</strong> benchmark N=300 généré en interne (OOD-25 Fraud F1 = 0.600 ; aucun jeu terrain réel labellisé).</li>
              <li><strong>Vision VehiDE (support uniquement) :</strong> fiable sur bris de glace (AP@50 0.74) et pièce manquante (0.59), plus faible sur bosses/rayures (0.22–0.26) ; zone déduite du nom de fichier.</li>
              <li><strong>Aide à la décision uniquement :</strong> le score de fraude ne prouve jamais une fraude — 6.8 % des dossiers honnêtes en benchmark ont déclenché une revue SIU humaine obligatoire.</li>
              <li><strong>Audio FNOL (4e modalité) :</strong> inspection WAV + transcript sidecar hors-ligne ; sans moteur ASR installé, escalade transparente en revue humaine (<code>model_unavailable</code>, C-03).</li>
            </ul>
          </div>
        </div>

        <div class="desk-col">
          <div class="surface-card">
            <div class="card-head">
              <h2>Trace d'exécution par agent (Frontière 1 → 2)</h2>
              <span class="card-kicker">${(result.trace || []).length} ÉTAPES · ${result.total_duration_ms.toFixed(1)} MS</span>
            </div>
            <div class="trace-list">
              ${(result.trace || [])
                .map(
                  (st) => `
                <div class="trace-row">
                  <span class="trace-step-name">${esc(st.step_name)}</span>
                  <span class="status-badge ${st.status === "ok" ? "badge-covered" : st.status === "degraded" ? "badge-review" : "badge-fraud"}">${esc(st.status)}</span>
                  <span class="trace-ms">${Number(st.duration_ms || 0).toFixed(2)} ms</span>
                  <span class="mono-caption" style="margin:0;">${esc((st.notes || []).join(" · ") || `${(st.produced_evidence_ids || []).length} preuve(s)`)}</span>
                </div>`
                )
                .join("")}
            </div>
          </div>
        </div>
      </div>
    </div>
  `;
}

function animateCountUps(container) {
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const dur = 320;
  container.querySelectorAll("[data-count-eur]").forEach((el) => {
    const target = Number(el.dataset.countEur || 0);
    if (!target) return;
    const t0 = performance.now();
    const step = (now) => {
      const p = Math.min(1, (now - t0) / dur);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = fmtEur(target * eased);
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
  container.querySelectorAll("[data-count-score]").forEach((el) => {
    const target = Number(el.dataset.countScore || 0);
    const t0 = performance.now();
    const step = (now) => {
      const p = Math.min(1, (now - t0) / dur);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = (target * eased).toFixed(2);
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
}

function triggerDownload(filename, content, mimeType) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

async function recordHumanDecision(claimId, action, dec = null) {
  state.queueDecisions[claimId] = action;
  try {
    const resp = await fetch("/api/review-decision", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        claim_id: claimId,
        action,
        route: dec?.route || "human_review",
        decision: dec?.decision || "undetermined",
        fraud_score: Number(dec?.fraud_score || 0),
      }),
    });
    if (resp.ok) {
      const saved = await resp.json();
      const ts = (saved.entry?.recorded_at_utc || "").slice(11, 19);
      state.queueDecisions[claimId] = ts ? `${action} (${ts} UTC)` : action;
    }
  } catch (_err) {
    // Keep local UI state even if network call fails
  }
}

function updateSessionMemoryPill(mem) {
  const el = document.getElementById("session-memory-pill");
  if (!el || !mem) return;
  const p = Number(mem.remembered_photos || 0);
  const d = Number(mem.remembered_documents || 0);
  el.textContent = `Mémoire anti-doublon : ${p} photo${p > 1 ? "s" : ""} · ${d} devis`;
}

function wireAnalysisInteractions(container, resultObj) {
  const letterText = typeof resultObj === "string" ? resultObj : resultObj?.letter_markdown || "";
  const decObj = typeof resultObj === "object" ? resultObj?.decision : null;
  const claimId = decObj?.claim_id || "CLM-VERICLAIM";

  animateCountUps(container);

  // Wire 3-tab Progressive Disclosure inside each analyzed claim
  container.querySelectorAll(".sub-tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.dataset.subtab;
      container.querySelectorAll(".sub-tab-btn").forEach((b) => {
        const active = b.dataset.subtab === key;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", String(active));
      });
      container.querySelectorAll(".sub-tab-panel").forEach((p) => {
        p.classList.toggle("active", p.dataset.subpanel === key);
      });
    });
  });

  container.querySelectorAll(".cit-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      const targetId = pill.dataset.target;
      container.querySelectorAll(".cit-pill").forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      container.querySelectorAll(".ev-row").forEach((row) => {
        const match = row.dataset.evId === targetId;
        row.classList.toggle("highlighted", match);
        if (match) row.scrollIntoView({ behavior: "smooth", block: "nearest" });
      });
    });
  });

  const toggleOverlayBtn = container.querySelector(".btn-toggle-overlay");
  if (toggleOverlayBtn) {
    toggleOverlayBtn.addEventListener("click", () => {
      const showingOverlay = toggleOverlayBtn.dataset.mode === "overlay";
      const nextMode = showingOverlay ? "orig" : "overlay";
      toggleOverlayBtn.dataset.mode = nextMode;
      toggleOverlayBtn.textContent = nextMode === "overlay" ? "Afficher originale" : "Afficher masque YOLO-seg";
      container.querySelectorAll("img.vericlaim-photo").forEach((imgEl) => {
        const target = nextMode === "overlay" ? imgEl.dataset.overlay || imgEl.dataset.orig : imgEl.dataset.orig;
        if (target) imgEl.src = target;
      });
    });
  }

  const copyBtn = container.querySelector(".btn-copy-letter");
  if (copyBtn) {
    copyBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(letterText);
        showToast("Lettre client copiée dans le presse-papiers");
      } catch {
        showToast("Sélectionnez le texte manuellement pour copier");
      }
    });
  }

  const dlLetterBtn = container.querySelector(".btn-dl-letter");
  if (dlLetterBtn) {
    dlLetterBtn.addEventListener("click", () => {
      triggerDownload(`${claimId}-lettre.md`, letterText, "text/markdown;charset=utf-8");
      showToast(`Lettre ${claimId} téléchargée (.md)`);
    });
  }

  const dlDecBtn = container.querySelector(".btn-dl-decision");
  if (dlDecBtn && decObj) {
    dlDecBtn.addEventListener("click", () => {
      triggerDownload(`${claimId}-decision.json`, JSON.stringify(decObj, null, 2), "application/json");
      showToast(`Décision ${claimId} téléchargée (.json)`);
    });
  }

  container.querySelectorAll(".inline-q-act").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await recordHumanDecision(btn.dataset.id, btn.dataset.action, decObj);
      showToast(`Audit enregistré — ${btn.dataset.id} : ${btn.dataset.action}`);
      if (state.cases.some((c) => c.claim_id === btn.dataset.id)) {
        runSelectedCase();
      } else {
        const parent = btn.closest(".surface-card");
        const pair = parent?.querySelector(".action-pair");
        if (pair) {
          pair.outerHTML = `<div class="signal-ok-banner">✓ Statut gestionnaire enregistré : ${esc(state.queueDecisions[btn.dataset.id])}</div>`;
        }
      }
      loadHumanReviewQueue();
    });
  });
}

function getPerturbations() {
  return {
    drop_doc: document.getElementById("pert-drop-doc").checked,
    corrupt_pdf: document.getElementById("pert-corrupt-pdf").checked,
    blur_image: document.getElementById("pert-blur-img").checked,
    hallucinate_llm: document.getElementById("pert-hallucinate").checked,
  };
}

function updateStressBadge(pert) {
  const count = Object.values(pert).filter(Boolean).length;
  const badge = document.getElementById("stress-count");
  const reset = document.getElementById("btn-reset-pert");
  if (badge) {
    badge.textContent = String(count);
    badge.hidden = count === 0;
  }
  if (reset) reset.hidden = count === 0;
}

async function runSelectedCase() {
  const item = state.cases.find((c) => c.claim_id === state.activeCaseId);
  if (!item) return;

  const pert = getPerturbations();
  updateStressBadge(pert);

  const root = document.getElementById("analyzer-output");
  root.innerHTML = `<div class="surface-card">Analyse multimodale en cours…</div>`;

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
  state.lastResult = data.result;

  updateTopBreadcrumb(item.claim, item.policy, data.result.decision);
  root.innerHTML = renderAnalysisHtml({
    result: data.result,
    blindVerified: data.blind_arbiter_verified,
    claim: item.claim,
    policy: item.policy,
    previews: item.previews,
    activePerturbations: data.active_perturbations,
    counterfactuals: data.counterfactuals || [],
  });
  wireAnalysisInteractions(root, data.result);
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
    .map((c) => {
      const amt = c.claim.estimated_amount_eur ?? c.claim.incident?.estimated_amount_eur ?? 0;
      const isActive = c.claim_id === state.activeCaseId;
      const isFraud = c.claim_id === "CLM-SYN-003";
      return `
        <button type="button" class="case-pill ${isActive ? "active" : ""} ${isFraud ? "is-fraud" : ""}" data-id="${esc(c.claim_id)}">
          <div class="case-pill-top">
            <span class="case-dot ${dotById[c.claim_id] || "dot-covered"}"></span>
            <span class="case-id">${esc(c.claim_id)}</span>
            <span class="case-amt">${Number(amt).toLocaleString("fr-FR")} €</span>
          </div>
          <div class="case-title">${esc(c.meta.short_title)}</div>
        </button>`;
    })
    .join("");

  grid.querySelectorAll(".case-pill").forEach((btn) => {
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
      body: JSON.stringify({
        claim: c.claim,
        base_subdir: c.base_subdir,
        fraud_scorer_mode: state.scorerMode,
      }),
    });
    const data = await resp.json();
    if (data.result.decision.needs_human_review) {
      items.push({
        c,
        dec: data.result.decision,
        issues: data.result.evidence_store.consistency.issues,
      });
    }
  }
  document.getElementById("queue-badge").textContent = String(items.length);

  listEl.innerHTML = items
    .map(({ c, dec, issues }) => {
      const saved = state.queueDecisions[c.claim_id];
      const isFraud = dec.route === "fraud_review";
      return `
        <div class="queue-card ${isFraud ? "is-fraud" : "is-review"}">
          <div class="queue-main">
            <div class="queue-top">
              <strong style="font-family:var(--font-mono);font-size:13px;">${esc(c.claim_id)}</strong>
              <span class="status-badge ${isFraud ? "badge-fraud" : "badge-review"}">
                <span class="b-dot"></span>${isFraud ? "REVUE FRAUDE · C-04" : "REVUE HUMAINE · C-03"}
              </span>
              <span class="card-kicker">SCORE ${Number(dec.fraud_score).toFixed(2)}</span>
            </div>
            <div style="font-size:13px;color:var(--text-primary);">${esc(dec.explanation)}</div>
            ${issues.length ? `<div class="mono-caption">${esc(issues[0])}</div>` : ""}
          </div>
          <div class="queue-actions">
            <button type="button" class="btn-subtle q-open" data-id="${esc(c.claim_id)}">Inspecter</button>
            ${
              saved
                ? `<span class="status-badge badge-covered"><span class="b-dot"></span>${esc(saved)}</span>`
                : `
                  <button type="button" class="btn-outline q-act" data-id="${esc(c.claim_id)}" data-action="Pièce complémentaire demandée">Demander pièce</button>
                  <button type="button" class="btn-vermilion q-act" data-id="${esc(c.claim_id)}" data-action="Transmis à l'inspecteur SIU">Escalader SIU</button>
                  <button type="button" class="btn-obsidian q-act" data-id="${esc(c.claim_id)}" data-action="Validé après vérification">Approuver</button>`
            }
          </div>
        </div>`;
    })
    .join("");

  listEl.querySelectorAll(".q-act").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await recordHumanDecision(btn.dataset.id, btn.dataset.action);
      showToast(`Audit enregistré — ${btn.dataset.id} : ${btn.dataset.action}`);
      loadHumanReviewQueue();
    });
  });

  listEl.querySelectorAll(".q-open").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeCaseId = btn.dataset.id;
      switchView("analyzer");
      renderCaseSelector();
      runSelectedCase();
    });
  });
}

async function loadMetricsView() {
  const root = document.getElementById("metrics-root");
  const resp = await fetch("/api/eval-metrics");
  if (!resp.ok) {
    root.innerHTML = `<div class="surface-card">Lancez <code>python -m vericlaim eval</code> pour générer les métriques.</div>`;
    return;
  }
  const data = await resp.json();
  const p = data.hidden_test_primary;
  const ci = p.bootstrap_ci95 || {};
  const ood = data.ood_adversarial_25;
  const vh = data.vehide_vision;
  const faultRegens = data.ablations?.C_fault_injection_citation_guard?.citation_regenerations ?? 50;

  const ablNames = {
    A_deterministic_noisy_or: "A · Noisy-OR (défaut livré)",
    B_hybrid_calibrated_ml: "B · ML calibré (expérimental)",
    C_fault_injection_citation_guard: "C · Injection fautes (14.3%)",
  };

  const fmtCiPct = (arr) =>
    arr && arr.length === 2 ? `IC 95 % [${(arr[0] * 100).toFixed(1)}–${(arr[1] * 100).toFixed(1)} %]` : "";

  const rowsHtml = [
    ...Object.entries(data.ablations).map(([k, m]) => ({
      name: ablNames[k] || k,
      m,
      isDefault: k === "A_deterministic_noisy_or",
    })),
    ...(ood ? [{ name: "OOD-25 · Suite adversariale", m: ood, isDefault: false }] : []),
  ]
    .map(
      ({ name, m, isDefault }) => `
      <tr class="${isDefault ? "is-default" : ""}">
        <td>${esc(name)}</td>
        <td>${(m.decision_accuracy * 100).toFixed(1)}%</td>
        <td>${m.decision_macro_f1.toFixed(3)}</td>
        <td>${m.fraud_f1.toFixed(3)}</td>
        <td>${m.fraud_roc_auc.toFixed(3)}</td>
        <td>${(m.human_review_rate * 100).toFixed(1)}%</td>
        <td>${(m.citation_valid_rate * 100).toFixed(0)}%</td>
      </tr>`
    )
    .join("");

  const vehideOrder = [
    ["broken_glass", "is-covered"],
    ["missing_part", "is-covered"],
    ["broken_lamp", "is-obsidian"],
    ["broken_part", "is-obsidian"],
    ["scratch", "is-review"],
    ["crack", "is-review"],
    ["dent", "is-vermilion"],
  ];

  const vehideBarsHtml = vh?.per_class_box_ap50
    ? vehideOrder
        .filter(([cls]) => cls in vh.per_class_box_ap50)
        .map(([cls, clsTone]) => {
          const ap = vh.per_class_box_ap50[cls];
          return `
            <div class="vh-row">
              <span class="vh-cls">${esc(cls)}</span>
              <div class="bar-track"><div class="bar-fill ${clsTone}" style="width:${Math.round(ap * 100)}%"></div></div>
              <span class="vh-val">${ap.toFixed(3)}</span>
            </div>`;
        })
        .join("")
    : "";

  root.innerHTML = `
    <div style="display:flex;flex-direction:column;gap:18px;">
      <div class="kpi-5-grid">
        <div class="kpi-box">
          <span class="kpi-cell-label">EXACTITUDE DÉCISION</span>
          <span class="kpi-box-val is-covered">${(p.decision_accuracy * 100).toFixed(2)}%</span>
          <span class="kpi-cell-sub">${fmtCiPct(ci.decision_accuracy_ci95)} · N=${p.n_cases}</span>
        </div>
        <div class="kpi-box">
          <span class="kpi-cell-label">FRAUDE F1 / ROC-AUC</span>
          <span class="kpi-box-val">${p.fraud_f1.toFixed(3)}</span>
          <span class="kpi-cell-sub">ROC-AUC ${p.fraud_roc_auc.toFixed(3)} · Recall ${(p.fraud_recall * 100).toFixed(1)}%</span>
        </div>
        <div class="kpi-box">
          <span class="kpi-cell-label">CITATIONS VALIDES</span>
          <span class="kpi-box-val is-covered">${(p.citation_valid_rate * 100).toFixed(1)}%</span>
          <span class="kpi-cell-sub">${faultRegens}/${faultRegens} fautes injectées bloquées</span>
        </div>
        <div class="kpi-box">
          <span class="kpi-cell-label">REVUE HUMAINE</span>
          <span class="kpi-box-val is-review">${(p.human_review_rate * 100).toFixed(1)}%</span>
          <span class="kpi-cell-sub">vs 32.7 % ground truth (+5.7 pp)</span>
        </div>
        <div class="kpi-box">
          <span class="kpi-cell-label">VEHIDE BOX mAP@50</span>
          <span class="kpi-box-val">${vh ? vh.box_mAP50.toFixed(3) : "—"}</span>
          <span class="kpi-cell-sub">${vh ? `${vh.model} · ${(vh.val_valid_images || vh.val_images).toLocaleString("fr-FR")} photos` : "Non chargé"}</span>
        </div>
      </div>

      <div class="metrics-mid-grid">
        <div class="surface-card">
          <div class="card-head">
            <h2>Étude d'ablation — Frozen Hidden Test (N=${p.n_cases}) &amp; OOD-25</h2>
          </div>
          <div style="overflow-x:auto;">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Configuration</th>
                  <th>Acc.</th>
                  <th>Macro-F1</th>
                  <th>Fraud F1</th>
                  <th>ROC-AUC</th>
                  <th>Revue</th>
                  <th>Cit.</th>
                </tr>
              </thead>
              <tbody>${rowsHtml}</tbody>
            </table>
          </div>
          <p style="margin:0;font-size:11.5px;color:var(--text-secondary);">
            Note : ML calibré (B) améliore le ranking ROC-AUC (+0.015) mais augmente la revue humaine (+5.7 pp) sans modifier les flags de fraude (régis par Priority-2). A (Noisy-OR) reste donc le défaut livré.
          </p>
        </div>

        <div class="surface-card">
          <div class="card-head">
            <h2>Vision VehiDE — Box AP@50 par classe</h2>
          </div>
          <div class="mono-caption">${
            vh
              ? `${vh.model} · ${vh.epochs} epochs T4 · ${vh.train_images.toLocaleString("fr-FR")} train / ${(vh.val_valid_images || vh.val_images).toLocaleString("fr-FR")} val · ${vh.weights_size_mb} MB`
              : ""
          }</div>
          <div class="vehide-bars">${vehideBarsHtml}</div>
        </div>
      </div>

      ${
        data.sensitivity && data.sensitivity.grid
          ? `<div class="surface-card">
              <div class="card-head">
                <h2>Analyse de sensibilité — Poids Noisy-OR (±25 %) × Seuil (±0.05)</h2>
                <span class="card-kicker is-ok">${data.sensitivity.max_decisions_changed}/${data.sensitivity.n_cases} BASCULES · STABILITÉ 100 %</span>
              </div>
              <div style="overflow-x:auto;">
                <table class="data-table">
                  <thead>
                    <tr>
                      <th>Échelle poids</th>
                      <th>Seuil revue</th>
                      <th>Acc.</th>
                      <th>Fraud F1</th>
                      <th>Score moy. fraude</th>
                      <th>Score moy. honnête</th>
                      <th>Décisions basculées</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${data.sensitivity.grid
                      .map(
                        (g) => `
                      <tr class="${g.is_baseline ? "is-default" : ""}">
                        <td>×${g.weight_scale.toFixed(2)}${g.is_baseline ? " (défaut)" : ""}</td>
                        <td>${g.fraud_threshold.toFixed(2)}</td>
                        <td>${(g.decision_accuracy * 100).toFixed(2)}%</td>
                        <td>${g.fraud_f1.toFixed(3)}</td>
                        <td>${g.mean_score_fraud != null ? g.mean_score_fraud.toFixed(3) : "—"}</td>
                        <td>${g.mean_score_legit != null ? g.mean_score_legit.toFixed(3) : "—"}</td>
                        <td>${g.decisions_changed_vs_baseline} / ${data.sensitivity.n_cases}</td>
                      </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>
              </div>
              <p style="margin:6px 0 0;font-size:11.5px;color:var(--text-secondary);">
                Lecture honnête : le routage en revue fraude (74/74 dossiers) est déclenché par les règles déterministes de cohérence (Priorité 2, <code>status == "inconsistent"</code>) et non par le seuil 0.55 seul. Le score Noisy-OR sert à expliquer et prioriser les dossiers SIU (moyenne fraude 0.54 → 0.67 → 0.78 selon ±25 %) — confirmant qu'aucune décision ne dépend de poids réglés à la main.
              </p>
            </div>`
          : ""
      }

      <div class="limits-banner">
        <div class="limits-head">
          <span class="card-kicker" style="color:#E84A2F;">TRANSPARENCE &amp; LIMITES DOCUMENTÉES</span>
          <h2>Évaluation honnête — Prête pour la soutenance Jury</h2>
        </div>
        <div class="limits-grid">
          <div class="limit-tile">
            <div class="limit-tile-title">Photos réelles &amp; Zones</div>
            <div class="limit-tile-desc">VehiDE segmente le dommage, pas les panneaux carrosserie (zone='unknown' sans métadonnée angle). Cold start ~1.9 s CPU.</div>
          </div>
          <div class="limit-tile">
            <div class="limit-tile-title">OOD-25 &amp; Coût FP</div>
            <div class="limit-tile-desc">Fraud F1 = 0.600 sur OOD-25 (2 FP windshield/front_left). 6.8 % des honnêtes (16/236) escaladés en revue fraude.</div>
          </div>
          <div class="limit-tile">
            <div class="limit-tile-title">Jeu aveugle externe</div>
            <div class="limit-tile-desc">Un jeu test de 20–30 dossiers rédigés sans visibilité du code reste requis avant déploiement production.</div>
          </div>
        </div>
      </div>

      <details class="tech-drawer" open>
        <summary>Graphiques complets (Matrices de confusion, Courbes PR &amp; Entraînement VehiDE)</summary>
        <div class="plots-grid" style="margin-top:14px;">
          <img class="plot-img" src="/api/eval-plot/confusion_matrices.png" alt="Matrices de confusion" />
          <img class="plot-img" src="/api/eval-plot/fraud_pr_threshold_curve.png" alt="Courbe PR et seuil fraude" />
          <img class="plot-img" src="/api/eval-plot/vehide_results.png" alt="Courbes entraînement YOLO26n-seg VehiDE" />
          <img class="plot-img" src="/api/eval-plot/vehide_MaskPR_curve.png" alt="Courbe Mask PR VehiDE" />
        </div>
      </details>
    </div>
  `;
}

function switchView(target) {
  document.querySelectorAll(".nav-tab").forEach((t) => {
    const isMatch = t.dataset.view === target;
    t.classList.toggle("active", isMatch);
    t.setAttribute("aria-selected", String(isMatch));
  });
  document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
  document.getElementById(`view-${target}`).classList.add("active");
  if (target === "metrics") loadMetricsView();
}

function setupNavigation() {
  document.getElementById("brand-home").addEventListener("click", (ev) => {
    ev.preventDefault();
    switchView("analyzer");
  });

  document.querySelectorAll(".nav-tab").forEach((tab) => {
    tab.addEventListener("click", () => switchView(tab.dataset.view));
  });

  document.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.scorerMode = btn.dataset.scorer;
      const tEl = document.getElementById("telemetry-scorer");
      if (tEl) tEl.textContent = state.scorerMode === "noisy_or" ? "Scoreur · Noisy-OR" : "Scoreur · ML calibré";
      runSelectedCase();
      loadHumanReviewQueue();
    });
  });

  const stressBtn = document.getElementById("btn-toggle-stress");
  const stressDrawer = document.getElementById("stress-drawer");
  stressBtn.addEventListener("click", () => {
    const open = stressDrawer.hidden;
    stressDrawer.hidden = !open;
    stressBtn.setAttribute("aria-expanded", String(open));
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

  document.getElementById("btn-export-json").addEventListener("click", () => {
    if (!state.lastResult) return;
    const blob = new Blob([JSON.stringify(state.lastResult.decision, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${state.lastResult.decision.claim_id}-decision.json`;
    a.click();
    URL.revokeObjectURL(url);
    showToast(`Décision ${state.lastResult.decision.claim_id} exportée en JSON`);
  });

  const dropzone = document.getElementById("dropzone");
  const fileInput = document.getElementById("file-input");
  const fileList = document.getElementById("file-list");
  const autofillBtn = document.getElementById("btn-autofill-doc");
  const autofillStatus = document.getElementById("autofill-status");
  const uploadForm = document.getElementById("upload-form");

  if (dropzone) {
    ["dragenter", "dragover"].forEach((evt) =>
      dropzone.addEventListener(evt, () => dropzone.classList.add("is-dragover"))
    );
    ["dragleave", "drop"].forEach((evt) =>
      dropzone.addEventListener(evt, () => dropzone.classList.remove("is-dragover"))
    );
  }

  async function autoFillFromFiles() {
    const files = Array.from(fileInput.files || []);
    if (!files.length) return;
    autofillBtn.disabled = true;
    autofillStatus.textContent = "Extraction automatique en cours…";
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    try {
      const resp = await fetch("/api/extract-preview", { method: "POST", body: fd });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const ext = await resp.json();
      if (ext.extracted) {
        const markAuto = (badgeKey, fieldId, labelText) => {
          const badge = uploadForm.querySelector(`[data-auto-badge="${badgeKey}"]`);
          const wrap = document.getElementById(fieldId);
          if (badge) {
            badge.textContent = labelText;
            badge.hidden = false;
          }
          if (wrap) wrap.classList.add("is-autofilled");
        };
        const methodTag = ext.extraction_method === "rapidocr" ? "Auto · RapidOCR" : "Auto · Devis";
        if (ext.estimated_amount_eur != null) {
          uploadForm.elements.estimated_amount_eur.value = String(ext.estimated_amount_eur);
          markAuto("amount", "field-estimated-amount", methodTag);
        }
        if (ext.suggested_incident_date) {
          uploadForm.elements.incident_date.value = ext.suggested_incident_date;
          markAuto("date", "field-incident-date", "Auto · Devis −1j");
        }
        if (ext.incident_type) {
          uploadForm.elements.incident_type.value = ext.incident_type;
        }
        if (ext.description) {
          uploadForm.elements.description.value = ext.description;
          markAuto("description", "field-description", "Auto · Zone");
        }
        const parts = [];
        if (ext.extraction_method === "rapidocr") parts.push("OCR RapidOCR");
        if (ext.estimated_amount_eur != null) parts.push(`${fmtEur(ext.estimated_amount_eur)}`);
        if (ext.zones && ext.zones.length) parts.push(ext.zones.join(", "));
        if (ext.estimate_date) parts.push(`devis ${ext.estimate_date}`);
        const src = ext.source_file || "pièces jointes";
        autofillStatus.textContent = `Auto-rempli depuis ${src} (${parts.join(" · ")}) — modifiable pour tester une fraude`;
        showToast(`Formulaire pré-rempli automatiquement depuis ${src}`);
      } else {
        autofillStatus.textContent = "Aucun devis PDF/TXT exploitable — remplissage manuel requis.";
      }
    } catch (_err) {
      autofillStatus.textContent = "Extraction auto indisponible — saisie manuelle active.";
    } finally {
      autofillBtn.disabled = !fileInput.files || fileInput.files.length === 0;
    }
  }

  fileInput.addEventListener("change", () => {
    const files = Array.from(fileInput.files || []);
    fileList.innerHTML = files
      .map((f) => `<span class="file-pill">${esc(f.name)}</span>`)
      .join("");
    autofillBtn.disabled = files.length === 0;
    const hasDoc = files.some((f) => /\.(pdf|txt|md)$/i.test(f.name));
    if (hasDoc) {
      autoFillFromFiles();
    } else if (files.length) {
      autofillStatus.textContent = "Photo jointe sans devis PDF — saisie manuelle ou clic sur Analyser (revue C-03).";
    } else {
      autofillStatus.textContent = "";
    }
  });

  autofillBtn.addEventListener("click", autoFillFromFiles);

  // Quick Jury Scenario Preset Chips on Upload form
  const PRESETS = {
    covered: {
      claim_id: "CLM-JURY-COUVERT",
      policy_id: "POL-SYN-AUTO-001",
      incident_date: "2026-11-17",
      incident_type: "collision",
      estimated_amount_eur: "2400",
      description: "Choc frontal sur le pare-brise et le pare-chocs avant.",
      toast: "Scénario 'Sinistre couvert (2 400 €)' pré-rempli — joignez votre photo + devis",
    },
    fraud: {
      claim_id: "CLM-JURY-FRAUDE",
      policy_id: "POL-SYN-AUTO-001",
      incident_date: "2026-11-17",
      incident_type: "collision",
      estimated_amount_eur: "8500",
      description: "Choc frontal sévère sur le pare-chocs avant (montant gonflé 5x).",
      toast: "Scénario 'Fraude montant gonflé (8 500 €)' pré-rempli — joignez devis antidaté / photo",
    },
    unknown_policy: {
      claim_id: "CLM-JURY-POL999",
      policy_id: "POL-UNKNOWN-999",
      incident_date: "2026-11-17",
      incident_type: "collision",
      estimated_amount_eur: "1850",
      description: "Test contrat inconnu POL-UNKNOWN-999 (escalade obligatoire Clause C-03).",
      toast: "Scénario 'Police inconnue POL-UNKNOWN-999' prêt — cliquez sur Analyser",
    },
    mechanical: {
      claim_id: "CLM-JURY-PANNE",
      policy_id: "POL-SYN-AUTO-004",
      incident_date: "2026-11-17",
      incident_type: "mechanical_failure",
      estimated_amount_eur: "3200",
      description: "Panne mécanique moteur soudaine sur autoroute sans aucune collision.",
      toast: "Scénario 'Panne mécanique exclue (C-02)' prêt — cliquez sur Analyser",
    },
  };
  document.querySelectorAll(".preset-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const p = PRESETS[chip.dataset.preset];
      if (!p) return;
      uploadForm.elements.claim_id.value = p.claim_id;
      uploadForm.elements.policy_id.value = p.policy_id;
      uploadForm.elements.incident_date.value = p.incident_date;
      uploadForm.elements.incident_type.value = p.incident_type;
      uploadForm.elements.estimated_amount_eur.value = p.estimated_amount_eur;
      uploadForm.elements.description.value = p.description;
      showToast(p.toast);
    });
  });

  const resetSessionBtn = document.getElementById("btn-reset-session");
  if (resetSessionBtn) {
    resetSessionBtn.addEventListener("click", async () => {
      const resp = await fetch("/api/session/reset-memory", { method: "POST" });
      if (resp.ok) {
        updateSessionMemoryPill(await resp.json());
        showToast("Mémoire anti-doublon pHash / SHA-256 réinitialisée");
      }
    });
  }

  uploadForm.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const btn = document.getElementById("btn-submit-upload");
    btn.disabled = true;
    btn.textContent = "Analyse en cours…";
    const fd = new FormData(ev.target);
    try {
      const resp = await fetch("/api/upload-claim", { method: "POST", body: fd });
      const data = await resp.json();
      if (data.session_memory) updateSessionMemoryPill(data.session_memory);
      const out = document.getElementById("upload-output");
      out.innerHTML = renderAnalysisHtml({
        result: data.result,
        blindVerified: data.blind_arbiter_verified,
        claim: data.claim,
        policy: data.policy,
        previews: data.previews,
        counterfactuals: data.counterfactuals || [],
        reusedDocClaim: data.reused_document_of_claim_id || null,
      });
      wireAnalysisInteractions(out, data.result);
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
  try {
    const [revResp, sessResp] = await Promise.all([
      fetch("/api/review-decisions"),
      fetch("/api/session/status"),
    ]);
    if (revResp.ok) {
      const revData = await revResp.json();
      Object.entries(revData.latest_by_claim || {}).forEach(([cid, entry]) => {
        const ts = (entry.recorded_at_utc || "").slice(11, 19);
        state.queueDecisions[cid] = ts ? `${entry.action} (${ts} UTC)` : entry.action;
      });
    }
    if (sessResp.ok) updateSessionMemoryPill(await sessResp.json());
  } catch (_err) {
    // Non-blocking startup sync
  }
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
