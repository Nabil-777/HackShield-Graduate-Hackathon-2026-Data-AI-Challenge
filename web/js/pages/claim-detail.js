import { store } from "../core/store.js";
import {
  CLAUSES, ERROR_LABELS, SOURCE_LABELS, chip, emptyState, errorState, esc, evPill,
  fmtDate, fmtEur, fmtNum, fmtPct, icon, loadingState, riskBar, statusChip, statusOf, toast,
} from "../core/ui.js";

const tabs = [
  ["decision", "Décision"], ["pieces", "Pièces"], ["evidence", "Preuves"],
  ["letter", "Lettre"], ["trace", "Trace"],
];

const eventLabels = {
  collision: "Collision", mechanical_failure: "Panne mécanique", theft: "Vol",
  glass: "Bris de glace", weather: "Intempéries", unknown: "Non déterminé",
};
const documentLabels = {
  repair_estimate_document: "le devis du garage",
  police_report_document: "le procès-verbal de police",
  damage_image: "une photo du véhicule",
};
const severityLabels = { none: "aucun dommage notable", minor: "léger", moderate: "modéré", severe: "important" };
const signalTitles = {
  pre_incident_estimate: "Devis antérieur au sinistre",
  major_amount_discrepancy: "Écart important entre les montants",
  moderate_amount_discrepancy: "Écart entre les montants",
  severity_cost_mismatch: "Gravité déclarée et dommages visibles à vérifier",
  exif_before_incident: "Photo datée avant le sinistre",
  duplicate_image_phash: "Photo similaire à celle d’un autre dossier",
  zone_mismatch_form_vs_image: "Zone déclarée différente de la zone photographiée",
  zone_mismatch_doc_vs_image: "Zones différentes sur le devis et la photo",
  early_policy_claim: "Sinistre proche du début du contrat",
  late_reporting_delay: "Délai entre le sinistre et sa déclaration",
};
const proofTitles = {
  "ev-form-incident-date": "Date déclarée",
  "ev-form-incident-type": "Type de sinistre déclaré",
  "ev-form-missing-attachments": "Pièces à fournir",
  "ev-form-estimated-amount": "Montant déclaré",
  "ev-pdf-estimate-amount": "Montant du devis",
  "ev-policy-coverage": "Garanties du contrat",
  "ev-policy-not-found": "Contrat à vérifier",
};

const zoneLabels = {
  front_left: "l’avant gauche", front_right: "l’avant droit", front_bumper: "le pare-chocs avant", rear_bumper: "le pare-chocs arrière",
  rear_left: "l’arrière gauche", rear_right: "l’arrière droit", left_side: "le côté gauche", right_side: "le côté droit",
  windshield: "le pare-brise", hood: "le capot", roof: "le toit", engine: "le moteur", rear: "l’arrière",
};
const coverageLabels = { collision_damage: "dommages collision", theft: "vol", glass: "bris de glace", third_party_liability: "responsabilité civile" };

/** Plain-French sentence for a cited evidence (falls back to the pipeline sentence). */
export function plainProofText(ev) {
  const a = ev.attributes || {};
  switch (ev.evidence_id) {
    case "ev-form-missing-attachments": {
      const pieces = (a.missing_required_kinds || []).map((k) => documentLabels[k] || k);
      return pieces.length ? `Pièce obligatoire absente du dossier : ${pieces.join(", ")}.` : ev.claim;
    }
    case "ev-form-incident-type": {
      const zones = (a.declared_zones || []).map((z) => zoneLabels[z]).filter(Boolean);
      return `Sinistre déclaré : ${(eventLabels[a.event_type] || a.event_type || "non précisé").toLowerCase()}${zones.length ? `, sur ${zones.join(" et ")}` : ""}.`;
    }
    case "ev-form-incident-date":
      return a.incident_date ? `Le sinistre est déclaré le ${fmtDate(a.incident_date)}.` : ev.claim;
    case "ev-policy-coverage": {
      const cov = (a.coverages || []).map((c) => coverageLabels[c] || c);
      return cov.length ? `Garanties du contrat : ${cov.join(", ")}${a.deductible_eur ? ` · franchise ${fmtEur(a.deductible_eur)}` : ""}.` : ev.claim;
    }
    case "ev-pdf-estimate-amount":
      return a.amount_eur != null ? `Le devis du garage indique ${fmtEur(a.amount_eur)} TTC.` : ev.claim;
    default:
      break;
  }
  if (ev.source_type === "image" && a.severity) {
    const zone = zoneLabels[a.zone] || "la zone déclarée";
    return a.damage_detected === false || a.severity === "none"
      ? `La photo ne montre pas de dommage notable sur ${zone}.`
      : `La photo montre un dommage ${severityLabels[a.severity] || a.severity} sur ${zone}.`;
  }
  return ev.claim;
}

function evidenceMap(result) {
  return new Map((result.evidence_store?.evidences || []).map((ev) => [ev.evidence_id, ev]));
}

function sourceOf(ev) {
  return ev.evidence_id.startsWith("ev-policy-") ? "Contrat d’assurance" : (SOURCE_LABELS[ev.source_type] || "Pièce du dossier");
}

export function decisionExplanation(result) {
  const { decision } = result;
  const evidence = evidenceMap(result);
  const missing = evidence.get("ev-form-missing-attachments")?.attributes?.missing_required_kinds || [];
  const pieces = missing.map((kind) => documentLabels[kind]).filter(Boolean);
  const policy = evidence.get("ev-policy-coverage")?.attributes;

  if (decision.route === "fraud_review") {
    return "Les incohérences relevées dans le dossier doivent être vérifiées par un spécialiste avant toute décision.";
  }
  if (decision.route === "human_review") {
    if (evidence.has("ev-policy-not-found")) return "Le contrat déclaré n’a pas été retrouvé et doit être vérifié.";
    if (decision.error_states?.includes("invalid_input")) return "Des informations déclarées sont manquantes ou invalides et doivent être vérifiées.";
    if (pieces.length) return `Le dossier doit être complété avec ${new Intl.ListFormat("fr").format(pieces)}.`;
    if (decision.error_states?.includes("low_quality")) return "Une photo est trop peu lisible pour confirmer les dommages.";
    if (decision.error_states?.includes("extraction_failed")) return "Une pièce n’a pas pu être lue et doit être examinée par un gestionnaire.";
    return "Un gestionnaire doit examiner les pièces avant de confirmer la prise en charge.";
  }
  if (decision.decision === "covered") {
    const amount = evidence.get("ev-pdf-estimate-amount")?.attributes?.amount_eur;
    return amount != null && policy?.deductible_eur != null
      ? `Les pièces concordent avec la garantie. Le montant retenu correspond au devis de ${fmtEur(amount)} après déduction de la franchise de ${fmtEur(policy.deductible_eur)}.`
      : "Les pièces concordent avec la garantie prévue au contrat.";
  }
  if (decision.clause_citations?.includes("C-02")) return "Le contrat exclut les pannes mécaniques sans collision assurée.";
  if (policy?.in_effective_period === false) return "La date du sinistre est en dehors de la période de validité du contrat.";
  if (policy?.peril_covered_by_policy === false) return "Le type de sinistre déclaré ne fait pas partie des garanties souscrites.";
  return decision.explanation;
}

function signalText(signal, evidence) {
  const attributes = (id) => evidence.get(id)?.attributes || {};
  switch (signal.signal_id) {
    case "pre_incident_estimate": {
      const quoteDate = attributes("ev-pdf-estimate-date").estimate_date;
      const incidentDate = attributes("ev-form-incident-date").incident_date;
      if (quoteDate && incidentDate) {
        return `Le devis est daté du ${fmtDate(quoteDate)}, avant le sinistre déclaré le ${fmtDate(incidentDate)}.`;
      }
      break;
    }
    case "major_amount_discrepancy":
    case "moderate_amount_discrepancy": {
      const declared = attributes("ev-form-estimated-amount").estimated_amount_eur;
      const quoted = attributes("ev-pdf-estimate-amount").amount_eur;
      if (declared != null && quoted != null) {
        return `Le montant déclaré est de ${fmtEur(declared)}. Le devis indique ${fmtEur(quoted)}.`;
      }
      break;
    }
    case "severity_cost_mismatch": {
      const declared = severityLabels[attributes("ev-form-incident-type").declared_severity];
      const photo = signal.evidence_ids?.map((id) => evidence.get(id)).find((ev) => ev?.source_type === "image");
      const visible = severityLabels[photo?.attributes?.severity];
      if (declared && visible) {
        return `Le dommage déclaré est qualifié de « ${declared} ». L’analyse de la photo indique « ${visible} ».`;
      }
      break;
    }
  }
  // The citations are rendered as controls beside the description.
  return signal.description.replace(/\bev-[a-z0-9-]+:\s*/g, "").replace(/\s*\(ev-[a-z0-9-]+\)/g, "");
}

export function decisionReasons(result) {
  const { decision } = result;
  const evidence = evidenceMap(result);
  const signals = decision.fraud_signal_details || [];
  const cited = (decision.evidence_ids || []).map((id) => evidence.get(id))
    .filter((ev) => ev && !ev.attributes?.clause_id);

  if (signals.length) {
    return signals.map((signal) => ({
      title: signalTitles[signal.signal_id] || "Point à vérifier",
      text: signalText(signal, evidence),
      ids: signal.evidence_ids || [],
    }));
  }
  if (decision.fraud_signals?.length) {
    return decision.fraud_signals.map((description) => ({
      title: "Point à vérifier",
      text: signalText({ description }, evidence),
      ids: cited.map((ev) => ev.evidence_id),
    }));
  }

  return cited.map((ev) => ({
    title: proofTitles[ev.evidence_id] || sourceOf(ev),
    text: plainProofText(ev),
    ids: [ev.evidence_id],
  }));
}

function buildNextSteps(decision, evidence) {
  const clauseIds = (decision.clause_citations || []).map((id) => clauseProof(id, evidence)).filter(Boolean);
  const steps = [];
  const add = (text, ...ids) => steps.push({ text, ids: [...ids, ...clauseIds] });
  const errors = decision.error_states || [];

  if (decision.route === "fraud_review") {
    add("Vérifier les dates, montants ou dommages signalés avant de prendre une décision.", ...(decision.fraud_signal_details || []).flatMap((s) => s.evidence_ids));
    return steps;
  }
  if (decision.decision === "covered" && decision.route === "automatic") {
    add("Conservez la facture finale du garage pour la validation du règlement par l’assureur.", "ev-pdf-estimate-amount", "ev-policy-coverage");
    return steps;
  }
  if (decision.decision === "not_covered") {
    add("Consultez le projet de lettre pour connaître le motif contractuel. Vous pouvez demander un réexamen par un gestionnaire.", "ev-form-incident-type", "ev-policy-coverage");
    return steps;
  }

  if (errors.includes("invalid_input")) {
    add("Vérifiez la date du sinistre et le montant déclaré, puis soumettez à nouveau le dossier.", "ev-form-incident-date", "ev-form-estimated-amount");
  }
  if (evidence.has("ev-policy-not-found")) {
    add("Vérifiez le numéro de contrat déclaré.", "ev-policy-not-found");
  }

  const missing = evidence.get("ev-form-missing-attachments")?.attributes?.missing_required_kinds || [];
  if (missing.includes("repair_estimate_document")) {
    add("Joignez le devis de réparation du garage au format PDF.", "ev-form-missing-attachments");
  }
  if (missing.includes("police_report_document")) {
    add("Joignez le procès-verbal de police au format PDF.", "ev-form-missing-attachments");
  }
  if (missing.includes("damage_image")) {
    add("Joignez une photo nette et bien éclairée de la zone endommagée.", "ev-form-missing-attachments");
  }

  for (const ev of evidence.values()) {
    const attrs = ev.attributes || {};
    if (ev.source_type === "image" && (
      attrs.usable === false || ["low_quality", "no_vehicle_detected"].includes(attrs.quality_status)
    )) {
      add("Renvoyez une photo nette qui cadre le véhicule et la zone endommagée.", ev.evidence_id);
    } else if (ev.source_type === "pdf" && attrs.usable === false && !missing.includes("repair_estimate_document")) {
      add(`Renvoyez le document « ${ev.source_ref || "pièce illisible"} » au format PDF.`, ev.evidence_id);
    }
  }

  if (errors.includes("extraction_failed") || errors.includes("model_unavailable")) {
    add("Faites examiner par un gestionnaire les pièces que l’analyse automatique n’a pas pu traiter.");
  }
  if (!steps.length) {
    add("Un gestionnaire doit vérifier les pièces et les informations déclarées.", ...(decision.evidence_ids || []));
  }
  return steps.slice(0, 3);
}

function clauseProof(id, evidence) {
  return [...evidence.values()].find((ev) => ev.attributes?.clause_id === id)?.evidence_id;
}

function proofPills(ids, evidence) {
  const pills = [...new Set(ids)].filter((id) => evidence.has(id)).map((id) => evPill(id)).join("");
  return pills ? `<div class="detail-pills">${pills}</div>` : "";
}

function highlightClaim(ev) {
  const text = ev.claim || "";
  const attrs = ev.attributes || {};
  const amount = attrs.amount_eur ?? attrs.estimated_amount_eur;
  const candidates = [
    attrs.incident_date, attrs.estimate_date, attrs.policy_id, attrs.clause_id,
    amount != null ? `${Number(amount).toFixed(2)} EUR` : null,
    attrs.event_type, attrs.zone, ...(attrs.missing_required_kinds || []),
  ].filter(Boolean);
  const value = candidates.find((candidate) => text.includes(candidate));
  const separator = text.indexOf(": ");
  const start = value ? text.indexOf(value) : separator < 0 ? 0 : separator + 2;
  const end = value ? start + value.length : text.length;
  if (start >= end) return `<mark>${esc(text)}</mark>`;
  return `${esc(text.slice(0, start))}<mark>${esc(text.slice(start, end))}</mark>${esc(text.slice(end))}`;
}

function proofPanel(ev) {
  if (!ev) return `<h2 class="card-title">Preuve sélectionnée</h2><p class="muted">Choisissez une preuve pour afficher son extrait et sa source.</p>`;
  const attrs = ev.attributes || {};
  return `<h2 class="card-title">Preuve sélectionnée</h2>
    <span class="detail-proof-id mono small">${esc(ev.evidence_id)}</span>
    <div class="detail-source">
      <strong>${esc(sourceOf(ev))}</strong>
      ${ev.source_ref ? `<span class="mono small">${esc(ev.source_ref)}</span>` : ""}
    </div>
    <blockquote>${highlightClaim(ev)}</blockquote>
    <p class="small muted">Confiance de l’extraction <strong>${esc(fmtPct(ev.confidence))}</strong></p>
    ${Object.keys(attrs).length ? `<details><summary>Attributs de la preuve</summary>
      <pre>${esc(JSON.stringify(attrs, null, 2))}</pre></details>` : ""}`;
}

function section(title, body) {
  return `<section class="card card-pad detail-section">
    <h2 class="card-title">${title}</h2>${body}
  </section>`;
}

function waterfall(result, evidence) {
  const score = result.evidence_store?.fraud?.score ?? result.decision.fraud_score;
  const signals = result.decision.fraud_signal_details || [];
  const scoreLine = `<div class="row-between detail-score"><span>Score global</span>${score == null ? "—" : riskBar(score)}</div>`;
  if (!signals.length) {
    const summary = result.decision.fraud_risk === "unknown"
      ? "Certaines pièces manquent ou sont inexploitables. Le risque reste à évaluer."
      : "Aucune incohérence pondérée dans le score.";
    return section("Détail du score de risque", `${scoreLine}<p class="muted">${summary}</p>`);
  }
  return section("Détail du score de risque", `${scoreLine}
    <p class="small muted">Les contributions se combinent pour former le score global.</p>
    <ol class="detail-waterfall">${signals.map((signal) => {
      const value = Number(signal.contribution);
      const width = Math.min(100, Math.max(0, Number.isFinite(value) ? value * 100 : 0));
      return `<li>
        <div class="row-between"><span>${esc(signalTitles[signal.signal_id] || "Point à vérifier")}</span>
          <strong class="mono">${esc(fmtNum(signal.contribution, 3))}</strong></div>
        <span class="detail-risk-track" aria-hidden="true"><span style="width:${width}%"></span></span>
        ${proofPills(signal.evidence_ids || [], evidence)}
      </li>`;
    }).join("")}</ol>`);
}

function counterfactualPanel(counterfactuals, evidence) {
  const interventions = {
    "Sans le devis PDF complet": "Sans le devis du garage",
    "Sans la date du devis seul": "Sans la date du devis",
    "Sans le montant declare (formulaire)": "Sans le montant déclaré",
    "Sans les photos vehicule": "Sans les photos du véhicule",
  };
  return section("Ce qui changerait la décision", counterfactuals.length
    ? `<ul class="detail-items">${counterfactuals.map((cf) => {
      const decision = { route: cf.new_route, decision: cf.new_decision };
      const outcome = cf.new_route === "automatic" ? fmtEur(cf.new_eligible_amount_eur) : "Montant en attente";
      return `<li>
        <div class="row-between detail-wrap"><strong>${esc(interventions[cf.intervention] || cf.intervention)}</strong>
          ${cf.flipped ? chip("Décision modifiée", "human", "refresh") : chip("Décision maintenue", "info", "check-circle")}</div>
        <p class="muted">${esc(statusOf(decision).label)} · ${esc(outcome)} · Risque ${esc(fmtNum(cf.new_fraud_score))}</p>
        ${proofPills(cf.dropped_ids || [], evidence)}
      </li>`;
    }).join("")}</ul>`
    : `<p class="muted">Aucun scénario alternatif disponible pour ce dossier.</p>`);
}

function decisionPanel(result, data, evidence, reasons, previews) {
  const { decision } = result;
  const clauses = decision.clause_citations || [];
  return `
    ${section("Pourquoi", reasons.length ? `
      <p class="muted small">Ouvrez une preuve pour voir sa source.</p>
      <div class="detail-items">${reasons.map(({ title, text, ids }) =>
        `<article><h3>${esc(title)}</h3><p>${esc(text)}</p>${proofPills(ids, evidence)}</article>`
      ).join("")}</div>` : `<p class="muted">Aucun motif détaillé disponible.</p>`)}
    ${section("Clauses citées", clauses.length ? `
      <ul class="detail-items">${clauses.map((id) => `<li>
        <h3>${esc(id)}${CLAUSES[id] ? ` · ${esc(CLAUSES[id].title)}` : ""}</h3>
        ${CLAUSES[id] ? `<p>${esc(CLAUSES[id].text)}</p>` : ""}
        ${proofPills([clauseProof(id, evidence)], evidence)}
      </li>`).join("")}</ul>`
      : `<p class="muted">Aucune clause citée pour cette décision.</p>`)}
    ${waterfall(result, evidence)}
    ${section("Pièces analysées", `<div class="detail-file-summary">${pieceSummary(previews, evidence)}</div>
      <button class="btn btn-secondary" type="button" data-open-tab="pieces">${icon("document")} Voir les pièces</button>`)}
    ${counterfactualPanel(data.counterfactuals || [], evidence)}`;
}

function pieceSummary(previews, evidence) {
  return [
    ["form", "Déclaration", "form"],
    ["image", "Photos du véhicule", "photo"],
    ["pdf", "Documents", "document"],
  ].map(([type, label, iconName]) => {
    const items = [...evidence.values()].filter((ev) => ev.source_type === type);
    const received = type === "form" || previews.some((p) => p.kind === type || (type === "pdf" && p.kind === "text"));
    const state = !received ? chip("Non joint", "info", "info")
      : items.some((ev) => ev.attributes?.usable === false) ? chip("À vérifier", "human", "alert-triangle")
      : items.length ? chip("Analysé", "covered", "check-circle") : chip("Reçu", "info", "document");
    return `<div class="detail-file-state">${icon(iconName)}<div><strong>${label}</strong>
      <span class="small muted">${esc(items.length)} preuve${items.length > 1 ? "s" : ""}</span></div>${state}</div>`;
  }).join("");
}

function previewUrl(value, kind) {
  if (!value) return "";
  if (kind === "image" && /^data:image\/(?:png|jpeg|webp|svg\+xml);base64,[a-z\d+/=]+$/i.test(value)) return value;
  if (kind === "pdf" && /^data:application\/pdf;base64,[a-z\d+/=]+$/i.test(value)) return value;
  try {
    const url = new URL(value, location.origin);
    if (url.origin === location.origin && ["http:", "https:"].includes(url.protocol)) return url.href;
  } catch (_) { /* une pièce peut ne pas avoir d’aperçu */ }
  return "";
}

function piecesPanel(previews, evidence) {
  return `${section("Pièces analysées", `<div class="detail-file-summary">${pieceSummary(previews, evidence)}</div>`)}
    ${previews.length ? `<div class="detail-previews">${previews.map((piece) => {
      const url = previewUrl(piece.url, piece.kind);
      const overlay = previewUrl(piece.overlay_url, "image");
      const ids = [...evidence.values()].filter((ev) => ev.source_ref?.split("#")[0] === piece.name).map((ev) => ev.evidence_id);
      let media = `<p class="muted">Aperçu indisponible.</p>`;
      if (piece.kind === "image" && url) {
        media = `<img class="detail-photo" alt="${esc(piece.name)}" src="${esc(url)}" loading="lazy">`;
        if (overlay) media += `<button type="button" class="btn btn-secondary" data-overlay="${esc(overlay)}"
          data-original="${esc(url)}" aria-pressed="false">${icon("eye")} Afficher les zones détectées</button>`;
      } else if (piece.kind === "text") {
        media = `<pre class="detail-document">${esc(piece.content)}</pre>`;
      } else if (piece.kind === "pdf" && url) {
        media = `<a class="btn btn-secondary" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${icon("external")} Ouvrir le PDF</a>`;
      }
      return `<article class="card card-pad detail-preview"><h2 class="card-title">${esc(piece.name)}</h2>
        ${media}${proofPills(ids, evidence)}</article>`;
    }).join("")}</div>` : `<div class="card">${emptyState({ title: "Aucune pièce jointe", text: "La déclaration reste consultable dans les preuves." })}</div>`}`;
}

function evidencePanel(evidence) {
  if (!evidence.size) {
    return `<div class="card">${emptyState({ title: "Aucune preuve disponible" })}</div>`;
  }
  return `<section class="card detail-ledger">
    <header class="card-head"><h2 class="card-title">Toutes les preuves</h2><span class="small muted">${esc(evidence.size)} preuve${evidence.size > 1 ? "s" : ""}</span></header>
    <div class="detail-scroll" role="region" aria-label="Tableau des preuves" tabindex="0">
      <table class="table">
        <thead><tr><th scope="col">Identifiant</th><th scope="col">Source</th><th scope="col">Phrase</th><th scope="col" class="num">Confiance</th></tr></thead>
        <tbody>${[...evidence.values()].map((ev) => `<tr class="is-link" data-proof-row="${esc(ev.evidence_id)}">
          <td>${evPill(ev.evidence_id)}</td><td>${esc(sourceOf(ev))}</td>
          <td>${esc(ev.claim)}</td><td class="num">${esc(fmtPct(ev.confidence))}</td>
        </tr>`).join("")}</tbody>
      </table>
    </div>
  </section>`;
}

function inlineMarkdown(text, evidence) {
  return esc(text).replace(/\x60([^\x60]+)\x60|\*\*([^*]+)\*\*|\*([^*]+)\*/g, (_, code, bold, italic) => {
    if (code !== undefined) {
      const id = evidence.has(code) ? code : clauseProof(code, evidence);
      return id ? evPill(id) : `<code>${code}</code>`;
    }
    return bold !== undefined ? `<strong>${bold}</strong>` : `<em>${italic}</em>`;
  });
}

function letterMarkdown(markdown, evidence) {
  return markdown.trim().split(/\n\s*\n/).map((block) => {
    const heading = block.match(/^(#{1,4})\s+([^\n]+)$/);
    if (heading) {
      const level = heading[1].length + 1;
      return `<h${level}>${inlineMarkdown(heading[2], evidence)}</h${level}>`;
    }
    const lines = block.split(/\r?\n/);
    if (lines.every((line) => /^[-*] /.test(line))) {
      return `<ul>${lines.map((line) => `<li>${inlineMarkdown(line.slice(2), evidence)}</li>`).join("")}</ul>`;
    }
    return `<p>${lines.map((line) => inlineMarkdown(line, evidence)).join("<br>")}</p>`;
  }).join("");
}

function letterPanel(markdown, evidence) {
  if (!markdown?.trim()) return `<section class="card">${emptyState({ title: "Aucune lettre disponible" })}</section>`;
  return `<section class="card detail-letter">
    <div class="card-head detail-wrap">
      <h2 class="card-title">Projet de lettre</h2>
      <div class="row detail-wrap">
        <button type="button" class="btn btn-secondary" data-letter="copy">${icon("copy")} Copier</button>
        <button type="button" class="btn btn-secondary" data-letter="download">${icon("download")} Télécharger (.md)</button>
      </div>
    </div>
    <div class="card-body detail-letter-content">${letterMarkdown(markdown, evidence)}</div>
  </section>`;
}

const traceLabels = {
  intake_validation: "Validation du dossier",
  form_agent: "Lecture de la déclaration",
  policy_loader: "Recherche du contrat",
  image_agent: "Analyse des photos",
  document_agent: "Lecture des documents",
  audio_agent: "Analyse audio",
  contract_reasoner_rag: "Recherche des clauses",
  consistency_auditor: "Vérification de la cohérence",
  fraud_aggregator: "Calcul du score de risque",
  blind_arbiter: "Décision à partir des preuves",
};

function checkChip(ok, label) {
  if (ok == null) return chip(`${label} · contrôle indisponible`, "info", "help-circle");
  return ok ? chip(`${label} · vérifié`, "covered", "check-circle")
    : chip(`${label} · à vérifier`, "human", "alert-triangle");
}

function tracePanel(result, data, evidence) {
  const statuses = { ok: ["Terminé", "covered", "check-circle"], degraded: ["Partiel", "human", "alert-triangle"], error: ["Échec", "human", "x-circle"] };
  const steps = result.trace || [];
  return `${section("Contrôles de la décision", `<div class="detail-checks">
    ${checkChip(data.blind_arbiter_verified, "Arbitre à l’aveugle")}
    ${checkChip(data.citation_preconditions_met ?? result.citation_preconditions_met, "Validité des citations")}
  </div>`)}
  ${section("Étapes de l’analyse", `
    <p class="muted">Durée totale <strong>${esc(fmtNum(result.total_duration_ms, 1))} ms</strong></p>
    ${steps.length ? `<ol class="detail-items">${steps.map((step) => `<li>
      <div class="row-between detail-wrap"><strong>${esc(traceLabels[step.step_name] || step.step_name)}</strong>
        <span class="row detail-wrap">${chip(...(statuses[step.status] || statuses.degraded))}
          <span class="small mono">${esc(fmtNum(step.duration_ms, 1))} ms</span></span></div>
      ${step.error_states?.length ? `<p class="muted small">${step.error_states.map((state) => esc(ERROR_LABELS[state] || state)).join(" · ")}</p>` : ""}
      ${step.notes?.length ? `<details><summary>Détails de l’étape</summary><p class="small muted">${step.notes.map(esc).join(" · ")}</p></details>` : ""}
      ${proofPills(step.produced_evidence_ids || [], evidence)}
    </li>`).join("")}</ol>` : `<p class="muted">Aucune étape disponible.</p>`}`)}`;
}

function downloadLetter(markdown, id) {
  const url = URL.createObjectURL(new Blob([markdown], { type: "text/markdown;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `${id.replace(/[^a-z\d._-]/gi, "_")}-lettre.md`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function render(root, ctx) {
  const [id] = ctx.params;
  const base = `#/claim/${encodeURIComponent(id || "")}`;
  root.innerHTML = `<div class="page page-claim-detail">
    <nav class="crumbs" aria-label="Fil d’Ariane"><a href="#/claims">Dossiers</a>${icon("chevron-right")}
      <span class="mono" aria-current="page">${esc(id || "Détail du dossier")}</span></nav>
    <div data-detail-content>${loadingState("Chargement du dossier…")}</div>
  </div>`;

  const page = root.firstElementChild;
  const content = page.querySelector("[data-detail-content]");
  let record;
  let data;
  try {
    record = id && await store.record(id);
    if (record) data = record.origin === "upload" && record.data ? record.data : await store.result(id);
  } catch (err) {
    content.innerHTML = errorState(err);
    content.querySelector('[data-action="retry"]').addEventListener("click", () => ctx.navigate(base));
    return;
  }

  if (!record) {
    content.innerHTML = `<section class="card">${emptyState({
      title: "Dossier introuvable",
      text: "Vérifiez le numéro du dossier ou revenez à la liste.",
      action: `<a class="btn btn-secondary" href="#/claims">${icon("arrow-left")} Revenir aux dossiers</a>`,
    })}</section>`;
    return;
  }
  if (!data?.result?.decision) {
    content.innerHTML = errorState("La décision de ce dossier est indisponible.");
    content.querySelector('[data-action="retry"]').addEventListener("click", () => ctx.navigate(base));
    return;
  }

  const { result } = data;
  const { decision, letter_markdown: letter = "" } = result;
  const evidence = evidenceMap(result);
  const previews = record.previews || data.previews || [];
  const reasons = decisionReasons(result);
  const incident = record.claim?.incident || {};
  const event = evidence.get("ev-form-incident-type")?.attributes?.event_type || incident.type;
  const estimate = evidence.get("ev-pdf-estimate-amount")?.attributes?.amount_eur;
  const pending = decision.route === "human_review" || decision.route === "fraud_review";
  const state = statusOf(decision);
  const initialTab = ctx.query.get("tab");
  let active = tabs.some(([key]) => key === initialTab) ? initialTab : "decision";
  const requestedProof = ctx.query.get("ev");
  let selected = evidence.has(requestedProof) ? requestedProof
    : reasons.flatMap(({ ids }) => ids).find((key) => evidence.has(key)) ?? evidence.keys().next().value;
  let showExtraProof = Boolean(evidence.has(requestedProof));
  const facts = [
    ["Date de l’incident", esc(fmtDate(incident.date ?? record.claim?.incident_date))],
    ["Type de sinistre", esc(eventLabels[event] || event || "—")],
    ["Montant déclaré", esc(fmtEur(record.claim?.estimated_amount_eur ?? incident.estimated_amount_eur))],
    ["Montant du devis", esc(fmtEur(estimate))],
    ["Score de risque", decision.fraud_score == null ? "—" : riskBar(decision.fraud_score)],
  ];

  content.innerHTML = `<header class="card card-pad detail-verdict detail-verdict-${esc(state.tone)}">
    <div class="detail-verdict-main">
      <div>${statusChip(decision, { large: true })}
        <h1 class="page-title">${esc(state.headline)}</h1>
        <p class="page-sub">${esc(decisionExplanation(result))}</p>
      </div>
      ${pending ? `<a class="btn btn-primary" href="#/review/${esc(encodeURIComponent(id))}">${icon("user-check")} Prendre une décision</a>`
        : `<button type="button" class="btn btn-primary" data-letter="download"${letter ? "" : " disabled"}>${icon("download")} Télécharger la lettre</button>`}
    </div>
    <dl class="detail-outcome">
      <div><dt>Montant retenu</dt><dd>${esc(fmtEur(decision.eligible_amount_eur))}</dd>
        ${pending ? `<span class="small muted">En attente de décision</span>` : ""}</div>
      <div><dt>Confiance de l’analyse</dt><dd>${esc(fmtPct(decision.confidence))}</dd></div>
    </dl>
    <dl class="detail-facts">${facts.map(([label, value]) => `<div><dt>${label}</dt><dd>${value}</dd></div>`).join("")}</dl>
  </header>
  <div class="tabs" role="tablist" aria-label="Sections du dossier">
    ${tabs.map(([key, label]) => `<button id="claim-tab-${key}" type="button" class="tab" role="tab"
      data-tab="${key}" aria-controls="claim-tabpanel">${label}</button>`).join("")}
  </div>
  <div id="claim-tabpanel" role="tabpanel" tabindex="0"></div>`;

  const panel = content.querySelector("#claim-tabpanel");
  function updateProof() {
    const proof = panel.querySelector("[data-proof-panel]");
    if (proof) proof.innerHTML = proofPanel(evidence.get(selected));
    panel.querySelectorAll("[data-ev]").forEach((pill) => {
      pill.setAttribute("aria-pressed", String(pill.dataset.ev === selected));
    });
    panel.querySelectorAll("[data-proof-row]").forEach((row) => {
      row.classList.toggle("is-selected", row.dataset.proofRow === selected);
    });
  }

  function showTab() {
    content.querySelectorAll("[data-tab]").forEach((tab) => {
      const current = tab.dataset.tab === active;
      tab.setAttribute("aria-selected", String(current));
      tab.tabIndex = current ? 0 : -1;
    });
    panel.setAttribute("aria-labelledby", `claim-tab-${active}`);

    const body = {
      decision: () => decisionPanel(result, data, evidence, reasons, previews),
      pieces: () => piecesPanel(previews, evidence),
      evidence: () => evidencePanel(evidence),
      letter: () => letterPanel(letter, evidence),
      trace: () => tracePanel(result, data, evidence),
    }[active]();

    const hasSide = active === "decision" || active === "evidence" || showExtraProof;
    const nextSteps = active === "decision" ? section("Que faire maintenant ?", `
      <ol class="detail-next">${buildNextSteps(decision, evidence).map(({ text, ids }) =>
        `<li>${esc(text)}${proofPills(ids, evidence)}</li>`).join("")}</ol>`) : "";
    panel.innerHTML = hasSide
      ? `<div class="detail-columns">
          <div class="stack detail-main-panel">${body}</div>
          <div class="stack detail-side">
            <aside class="card card-pad detail-proof" data-proof-panel tabindex="-1" aria-label="Preuve sélectionnée"></aside>
            ${nextSteps}
          </div>
        </div>`
      : `<div class="stack">${body}</div>`;
    updateProof();
  }

  function activateTab(key) {
    if (key !== active) {
      active = key;
      showExtraProof = false;
      history.pushState(null, "", `${base}?tab=${encodeURIComponent(key)}`);
      showTab();
    }
    content.querySelector(`#claim-tab-${key}`).focus();
  }

  content.addEventListener("keydown", (event) => {
    if (event.target.getAttribute("role") !== "tab") return;
    const ix = tabs.findIndex(([key]) => key === active);
    const next = {
      ArrowLeft: (ix + tabs.length - 1) % tabs.length, ArrowRight: (ix + 1) % tabs.length,
      Home: 0, End: tabs.length - 1,
    }[event.key];
    if (next == null) return;
    event.preventDefault();
    activateTab(tabs[next][0]);
  });

  content.addEventListener("click", async (event) => {
    const tab = event.target.closest("[data-tab], [data-open-tab]");
    const letterAction = event.target.closest("[data-letter]")?.dataset.letter;
    const overlay = event.target.closest("[data-overlay]");
    const proofId = event.target.closest("[data-ev]")?.dataset.ev
      ?? event.target.closest("[data-proof-row]")?.dataset.proofRow;

    if (tab) {
      activateTab(tab.dataset.tab || tab.dataset.openTab);
    } else if (proofId && evidence.has(proofId)) {
      selected = proofId;
      if (!panel.querySelector("[data-proof-panel]")) {
        showExtraProof = true;
        showTab();
      } else {
        updateProof();
      }
      panel.querySelector("[data-proof-panel]").focus();
    } else if (overlay) {
      const enabled = overlay.getAttribute("aria-pressed") !== "true";
      overlay.setAttribute("aria-pressed", String(enabled));
      overlay.closest(".detail-preview").querySelector("img").src = enabled ? overlay.dataset.overlay : overlay.dataset.original;
    } else if (letterAction === "download" && letter) {
      downloadLetter(letter, id);
    } else if (letterAction === "copy" && letter) {
      try {
        await navigator.clipboard.writeText(letter);
        toast("Lettre copiée.");
      } catch (_) {
        toast("Copie indisponible. Vous pouvez télécharger la lettre.");
      }
    }
  });

  showTab();
}
