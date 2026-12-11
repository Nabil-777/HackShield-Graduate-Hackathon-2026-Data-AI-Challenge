// Shared UI helpers. Every page builds HTML strings with these and escapes ALL dynamic text with esc().

export const SPRITE = "/static/assets/icons/sprite.svg";
export const ILLU = (name) => `/static/assets/illustrations/${name}.svg`; // hero-welcome, empty-queue, empty-upload, empty-claims, error-file, analysis-running
export const SPOT = (name) => `/static/assets/spots/${name}.svg`;          // form-agent, image-agent, document-agent, contract-agent, arbiter

export function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/** Icon from the Codex sprite. Names: alert-triangle arrow-left car check-circle chevron-down chevron-right claims
 * clock contract copy document download euro external eye filter flag form help-circle home how-it-works info lab
 * lock metrics moon new-claim photo plus refresh review-queue scale search shield-check sparkline sun upload
 * user-check x-circle x */
export function icon(name, cls = "icon") {
  return `<svg class="${cls}" aria-hidden="true"><use href="${SPRITE}#i-${name}"/></svg>`;
}

const eurFmt = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
export const fmtEur = (v) => (v == null || Number.isNaN(Number(v)) ? "—" : eurFmt.format(Number(v)));
export const fmtPct = (v, digits = 1) => (v == null ? "—" : `${(Number(v) * 100).toFixed(digits).replace(".", ",")} %`);
export const fmtNum = (v, digits = 2) => (v == null ? "—" : Number(v).toFixed(digits).replace(".", ","));
export function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" });
}
export function fmtTime(iso) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
}

/**
 * Plain-language status from a decision object (result.decision).
 * Never accusatory: fraud_review = "Vérification renforcée", not "Fraude".
 */
export function statusOf(dec) {
  if (!dec) return { key: "info", label: "En cours", icon: "clock", tone: "info" };
  if (dec.route === "fraud_review")
    return { key: "fraud", label: "Vérification renforcée", short: "Revue fraude", icon: "flag", tone: "fraud",
      headline: "Des incohérences demandent une vérification", clause: "C-04" };
  if (dec.route === "human_review")
    return { key: "human", label: "Revue humaine", short: "Revue humaine", icon: "user-check", tone: "human",
      headline: "Un gestionnaire doit compléter ce dossier", clause: "C-03" };
  if (dec.decision === "covered")
    return { key: "covered", label: "Couvert", short: "Couvert", icon: "check-circle", tone: "covered",
      headline: "Sinistre couvert — règlement automatique", clause: "C-01" };
  if (dec.decision === "not_covered")
    return { key: "excluded", label: "Non couvert", short: "Non couvert", icon: "x-circle", tone: "excluded",
      headline: "Ce sinistre n'est pas couvert par le contrat", clause: "C-02" };
  return { key: "human", label: "À vérifier", short: "À vérifier", icon: "help-circle", tone: "human",
    headline: "Décision à confirmer par un gestionnaire", clause: "C-03" };
}

const CHIP_CLASS = { covered: "chip-covered", excluded: "chip-excluded", human: "chip-human", fraud: "chip-fraud", info: "chip-info" };

/** Status chip = colour + icon + word. */
export function statusChip(dec, { large = false } = {}) {
  const s = statusOf(dec);
  return `<span class="chip ${CHIP_CLASS[s.tone]}${large ? " chip-lg" : ""}">${icon(s.icon)}${esc(s.label)}</span>`;
}

export function chip(text, tone = "info", iconName = null) {
  return `<span class="chip ${CHIP_CLASS[tone] || "chip-info"}">${iconName ? icon(iconName) : ""}${esc(text)}</span>`;
}

/** Fraud risk score 0..1 as a small bar + number. Bands: <0.30 low, <0.55 mid, ≥0.55 high (threshold). */
export function riskBar(score) {
  const s = Math.max(0, Math.min(1, Number(score) || 0));
  const cls = s >= 0.55 ? "is-high" : s >= 0.3 ? "is-mid" : "";
  const word = s >= 0.55 ? "élevé" : s >= 0.3 ? "modéré" : "faible";
  return `<span class="risk" title="Score de risque ${fmtNum(s)} (${word})"><span class="risk-track"><span class="risk-fill ${cls}" style="width:${(s * 100).toFixed(0)}%"></span></span><span class="small">${fmtNum(s)}</span><span class="sr-only">risque ${word}</span></span>`;
}

/** Clickable evidence/citation pill. Pages listen for clicks on [data-ev]. */
export function evPill(id, { pressed = false } = {}) {
  return `<button type="button" class="ev-pill" data-ev="${esc(id)}" aria-pressed="${pressed}">${esc(id)}</button>`;
}

export function emptyState({ img = "empty-claims", title, text = "", action = "" }) {
  return `<div class="state"><img src="${ILLU(img)}" alt="" />${title ? `<h3>${esc(title)}</h3>` : ""}${text ? `<p>${esc(text)}</p>` : ""}${action}</div>`;
}

export function errorState(err, retryLabel = "Réessayer") {
  return `<div class="state"><img src="${ILLU("error-file")}" alt="" /><h3>Impossible de charger cette page</h3><p>${esc(err?.message || err)}</p><button class="btn btn-secondary" data-action="retry">${icon("refresh")}${esc(retryLabel)}</button></div>`;
}

export function loadingState(text = "Chargement…") {
  return `<div class="state" role="status"><span class="spinner" aria-hidden="true"></span><p>${esc(text)}</p></div>`;
}

let toastTimer;
export function toast(message) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 3000);
}

/** Plain-French labels for pipeline error states. */
export const ERROR_LABELS = {
  invalid_input: "Fichier ou donnée invalide",
  missing_required_document: "Pièce obligatoire manquante",
  low_quality: "Photo de qualité insuffisante",
  extraction_failed: "Lecture du document impossible",
  model_unavailable: "Module indisponible (repli local)",
  citation_invalid: "Citation inventée bloquée",
  needs_human_review: "Validation humaine requise",
};

export const CLAUSES = {
  "C-01": { title: "Garantie dommages collision", text: "Couvre les dommages matériels directs résultant d'une collision déclarée pendant la période de validité du contrat." },
  "C-02": { title: "Exclusion panne mécanique", text: "Les pannes mécaniques, électriques ou d'usure sans collision assurée sont exclues." },
  "C-03": { title: "Pièces justificatives obligatoires", text: "Une pièce manquante ou illisible ne prouve pas une fraude mais exige une revue humaine." },
  "C-04": { title: "Revue spécialisée", text: "Toute incohérence entre dates, montants ou dommages déclenche une revue humaine, jamais un refus automatique." },
  "C-05": { title: "Franchise", text: "La franchise prévue au contrat est déduite du montant retenu sur devis vérifié." },
};

export const SOURCE_LABELS = { form: "Déclaration", image: "Photo", pdf: "Devis", contract: "Contrat", policy: "Police", audio: "Audio" };
