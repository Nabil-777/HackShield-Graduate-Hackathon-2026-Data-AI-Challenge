// #/home — "Bonjour, voici vos dossiers du jour". Mockup: design/redesign/mockups/Main.dc.html
import { api } from "../core/api.js";
import { store } from "../core/store.js";
import {
  esc, icon, fmtEur, fmtPct, fmtNum, statusOf, statusChip, emptyState, errorState, ILLU, ERROR_LABELS,
} from "../core/ui.js";

const REVIEW_ROUTES = new Set(["human_review", "fraud_review"]);

const decOf = (r) => r.data?.result?.decision || null;
const declaredAmount = (r) => r.claim?.estimated_amount_eur ?? r.claim?.incident?.estimated_amount_eur ?? null;

function fmtDuration(ms) {
  if (ms == null || Number.isNaN(Number(ms))) return "—";
  const v = Number(ms);
  return v < 1000 ? `${Math.round(v)} ms` : `${fmtNum(v / 1000, 1)} s`;
}

function todayLabel() {
  const s = new Date().toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  return s.charAt(0).toUpperCase() + s.slice(1);
}

const plural = (n, one, many) => `${n} ${n > 1 ? many : one}`;

/** Main reason a claim went to review, in plain French. */
function reviewReason(rec) {
  const dec = decOf(rec);
  if (dec?.route === "fraud_review") {
    const n = (dec.fraud_signal_details || dec.fraud_signals || []).length;
    const base = n ? plural(n, "incohérence à vérifier", "incohérences à vérifier") : "Incohérences à vérifier";
    return rec.meta?.summary ? `${base} · ${rec.meta.summary}` : base;
  }
  const err = (dec?.error_states || []).find((e) => e !== "needs_human_review" && ERROR_LABELS[e]);
  if (err) return rec.meta?.summary ? `${ERROR_LABELS[err]} · ${rec.meta.summary}` : ERROR_LABELS[err];
  return rec.meta?.summary || "Décision à confirmer par un gestionnaire";
}

function priorityRow(rec) {
  const dec = decOf(rec);
  const s = statusOf(dec);
  const isFraud = dec?.route === "fraud_review";
  const right = isFraud
    ? `<span class="home-row-metric-label">Score de risque</span><span class="home-row-metric is-fraud">${esc(fmtNum(dec.fraud_score))}</span>`
    : `<span class="home-row-metric-label">Montant déclaré</span><span class="home-row-metric">${esc(fmtEur(declaredAmount(rec)))}</span>`;
  return `<li><a class="home-row" href="#/review/${encodeURIComponent(rec.claim_id)}">
    <span class="home-row-icon is-${esc(s.tone)}">${icon(s.icon)}</span>
    <span class="home-row-main">
      <span class="home-row-top"><span class="mono home-row-id">${esc(rec.claim_id)}</span>${statusChip(dec)}</span>
      <span class="home-row-text">${esc(reviewReason(rec))}</span>
    </span>
    <span class="home-row-side">${right}</span>
    ${icon("chevron-right", "icon home-row-chevron")}
  </a></li>`;
}

function autoRow(rec) {
  const dec = decOf(rec);
  const s = statusOf(dec);
  const amount = dec?.decision === "covered" ? `, ${fmtEur(dec.eligible_amount_eur)}` : "";
  const clauses = (dec?.clause_citations || []).join(", ");
  const sub = [rec.meta?.short_title, clauses].filter(Boolean).join(" · ");
  return `<li><a class="home-auto" href="#/claim/${encodeURIComponent(rec.claim_id)}">
    <span class="home-dot is-${esc(s.tone)}" aria-hidden="true"></span>
    <span class="home-auto-main">
      <span><b class="mono">${esc(rec.claim_id)}</b> · ${icon(s.icon, "icon icon-sm")} ${esc(s.label)}${esc(amount)}</span>
      ${sub ? `<span class="home-auto-sub">${esc(sub)}</span>` : ""}
    </span>
  </a></li>`;
}

function kpi(label, value, sub, tone = "", iconName = "") {
  return `<div class="card kpi">
    <div class="kpi-label">${iconName ? icon(iconName, `icon icon-sm home-kpi-icon is-${tone}`) : ""}${esc(label)}</div>
    <div class="kpi-value">${esc(value)}</div>
    <div class="kpi-sub ${tone ? `is-${tone}` : ""}">${esc(sub)}</div>
  </div>`;
}

function renderData(all, decisions) {
  const latest = decisions?.latest_by_claim || {};
  const withDec = all.filter((r) => decOf(r));
  const auto = withDec.filter((r) => !REVIEW_ROUTES.has(decOf(r).route));
  const human = withDec.filter((r) => decOf(r).route === "human_review");
  const fraud = withDec.filter((r) => decOf(r).route === "fraud_review");
  const pending = [...human, ...fraud]
    .filter((r) => !latest[r.claim_id])
    .sort((a, b) => Number(decOf(b).fraud_score || 0) - Number(decOf(a).fraud_score || 0));

  const covered = auto.filter((r) => decOf(r).decision === "covered").length;
  const notCovered = auto.filter((r) => decOf(r).decision === "not_covered").length;
  const durations = withDec.map((r) => Number(r.data?.result?.total_duration_ms)).filter((v) => Number.isFinite(v));
  const mean = durations.length ? durations.reduce((a, b) => a + b, 0) / durations.length : null;
  const humanDone = human.filter((r) => latest[r.claim_id]).length;
  const fraudSignals = fraud.reduce((n, r) => n + (decOf(r).fraud_signal_details || decOf(r).fraud_signals || []).length, 0);

  const kpis = [
    kpi("Réglés automatiquement", String(auto.length),
      `${plural(covered, "couvert", "couverts")} · ${plural(notCovered, "non couvert", "non couverts")}`, "covered", "check-circle"),
    kpi("En revue humaine", String(human.length),
      humanDone ? `${humanDone} déjà décidé${humanDone > 1 ? "s" : ""}` : "Pièce ou information à compléter", "human", "user-check"),
    kpi("En vérification renforcée", String(fraud.length),
      fraud.length ? `${plural(fraudSignals, "incohérence", "incohérences")} entre pièces` : "Aucune incohérence relevée", "fraud", "flag"),
    kpi("Temps moyen d'analyse", fmtDuration(mean),
      `sur ${plural(durations.length, "dossier analysé", "dossiers analysés")}`, "", "clock"),
  ].join("");

  const priority = pending.length
    ? `<ul class="home-list" role="list">${pending.map(priorityRow).join("")}</ul>`
    : emptyState({ img: "empty-queue", title: "Rien à traiter", text: "Tous les dossiers en revue ont reçu une décision." });

  const autoList = auto.length
    ? `<ul class="home-auto-list" role="list">${auto.map(autoRow).join("")}</ul>`
    : `<p class="muted small">Aucun dossier réglé automatiquement pour l'instant.</p>`;

  return { kpis, priority, autoList, pendingCount: pending.length };
}

function reliabilityHtml(m) {
  const p = m?.hidden_test_primary;
  if (!p) return "";
  const parts = [];
  if (p.decision_accuracy != null)
    parts.push(`<span>Décisions correctes : <b>${esc(fmtPct(p.decision_accuracy))}</b>${p.n_cases ? ` sur ${esc(p.n_cases)} cas jamais vus` : ""}</span>`);
  if (p.fraud_f1 != null) parts.push(`<span>Détection des incohérences (F1) : <b>${esc(fmtNum(p.fraud_f1))}</b></span>`);
  const sens = m.sensitivity;
  if (sens && sens.max_decisions_changed != null) {
    const n = sens.n_cases ?? p.n_cases;
    parts.push(`<span>Décisions changées si l'on varie les réglages : <b>${esc(sens.max_decisions_changed)}${n ? ` / ${esc(n)}` : ""}</b></span>`);
  }
  if (!parts.length) return "";
  return `<span class="home-rel-title">${icon("shield-check", "icon icon-sm")}Fiabilité mesurée</span>${parts.join("")}
    <a class="home-rel-link" href="#/metrics">Détail des mesures ${icon("chevron-right", "icon icon-sm")}</a>`;
}

export async function render(root, ctx) {
  root.innerHTML = `<div class="page page-home">
    <header class="page-header home-header">
      <div>
        <p class="home-date">${esc(todayLabel())}</p>
        <h1 class="page-title">Bonjour, voici vos dossiers du jour</h1>
      </div>
      <form class="home-search" role="search" data-el="search-form">
        <label class="sr-only" for="home-search-input">Rechercher un dossier</label>
        ${icon("search")}
        <input id="home-search-input" type="search" autocomplete="off" placeholder="Rechercher un dossier, ex. CLM-SYN-003" data-el="search" />
        <kbd class="home-kbd" aria-hidden="true">/</kbd>
      </form>
    </header>

    <section class="card home-hero" aria-labelledby="home-hero-title">
      <div class="home-hero-text">
        <span class="home-pill" data-el="pending-pill">Chargement des dossiers…</span>
        <h2 id="home-hero-title">Les cas simples sont réglés. Il reste les dossiers où votre jugement compte.</h2>
        <p>Chaque proposition s'appuie sur des preuves que vous pouvez ouvrir en un clic. Rien n'est refusé pour suspicion de fraude sans un humain.</p>
        <div class="row home-hero-actions">
          <a class="btn btn-primary" href="#/new">${icon("plus")}Nouveau dossier</a>
          <a class="btn btn-secondary" href="#/review">Ouvrir la file de revue</a>
        </div>
      </div>
      <div class="home-hero-art"><img src="${ILLU("hero-welcome")}" alt="" /></div>
    </section>

    <div data-el="data">
      <section aria-label="Indicateurs du jour" class="grid grid-4 home-kpis" aria-busy="true">
        ${Array.from({ length: 4 }, () => `<div class="card kpi"><div class="skeleton home-sk-line"></div><div class="skeleton home-sk-big"></div><div class="skeleton home-sk-line"></div></div>`).join("")}
      </section>
      <div class="home-split">
        <section class="card home-priority"><div class="card-head"><h2 class="card-title">À traiter en priorité</h2></div>
          <div class="card-body" role="status"><div class="skeleton home-sk-row"></div><div class="skeleton home-sk-row"></div><span class="sr-only">Analyse des dossiers en cours…</span></div></section>
        <section class="card home-auto-card card-pad"><h2 class="card-title">Réglés automatiquement</h2><div class="skeleton home-sk-row"></div></section>
      </div>
    </div>

    <section class="home-rel" data-el="rel" aria-label="Fiabilité mesurée" hidden></section>
  </div>`;

  const page = root.querySelector(".page-home");
  const $ = (name) => page.querySelector(`[data-el="${name}"]`);
  let alive = true;
  let allClaims = [];

  // ----- Search -----
  const searchInput = $("search");
  $("search-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    const q = searchInput.value.trim();
    if (!q) { ctx.navigate("/claims"); return; }
    const up = q.toUpperCase();
    const exact = allClaims.find((r) => r.claim_id.toUpperCase() === up);
    const partial = allClaims.filter((r) => r.claim_id.toUpperCase().includes(up));
    const hit = exact || (partial.length === 1 ? partial[0] : null);
    if (hit) ctx.navigate(`/claim/${encodeURIComponent(hit.claim_id)}`);
    else ctx.navigate(`/claims?q=${encodeURIComponent(q)}`);
  });
  const onSlash = (ev) => {
    if (ev.key !== "/" || ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const t = ev.target;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    ev.preventDefault();
    searchInput.focus();
  };
  document.addEventListener("keydown", onSlash);

  // ----- Claims data -----
  async function loadClaims() {
    const box = $("data");
    try {
      const [all, decisions] = await Promise.all([store.all(), store.reviewDecisions()]);
      if (!alive) return;
      allClaims = all;
      const d = renderData(all, decisions);
      $("pending-pill").textContent = d.pendingCount
        ? `${d.pendingCount} dossier${d.pendingCount > 1 ? "s attendent" : " attend"} votre décision`
        : "Aucun dossier n'attend votre décision";
      $("pending-pill").classList.toggle("is-calm", !d.pendingCount);
      box.innerHTML = `
        <section aria-label="Indicateurs du jour" class="grid grid-4 home-kpis">${d.kpis}</section>
        <div class="home-split">
          <section class="card home-priority" aria-labelledby="home-prio-title">
            <div class="card-head"><h2 class="card-title" id="home-prio-title">À traiter en priorité</h2><a class="small home-link" href="#/review">Tout voir</a></div>
            ${d.priority}
          </section>
          <section class="card card-pad home-auto-card" aria-labelledby="home-auto-title">
            <h2 class="card-title" id="home-auto-title">Réglés automatiquement</h2>
            ${d.autoList}
            <a class="small home-link" href="#/claims">Voir tous les dossiers</a>
          </section>
        </div>`;
    } catch (err) {
      if (!alive) return;
      $("pending-pill").textContent = "Dossiers indisponibles";
      box.innerHTML = `<div class="card">${errorState(err)}</div>`;
      box.querySelector('[data-action="retry"]')?.addEventListener("click", () => {
        box.innerHTML = `<div class="card"><div class="state" role="status"><span class="spinner" aria-hidden="true"></span><p>Nouvel essai…</p></div></div>`;
        loadClaims();
      });
    }
  }

  // ----- Reliability strip (optional: hidden if metrics are unavailable) -----
  async function loadMetrics() {
    try {
      const m = await api.evalMetrics();
      if (!alive) return;
      const html = reliabilityHtml(m);
      if (html) { $("rel").innerHTML = html; $("rel").hidden = false; }
    } catch (_) { /* metrics file missing — strip stays hidden */ }
  }

  loadClaims();
  loadMetrics();

  return () => {
    alive = false;
    document.removeEventListener("keydown", onSlash);
  };
}
