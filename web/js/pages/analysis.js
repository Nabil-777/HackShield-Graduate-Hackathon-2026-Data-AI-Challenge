// #/analysis/<ID> — the pipeline at work, replayed from the REAL result.trace.
// ID === "upload": sends the pending upload (from #/new), then shows the claim it created.
// Mockup: design/redesign/mockups/Analysis.dc.html
import { api } from "../core/api.js";
import { store } from "../core/store.js";
import {
  esc, icon, fmtEur, fmtNum, statusOf, statusChip, ERROR_LABELS, ILLU, SPOT,
} from "../core/ui.js";
import { getPending, clearPending } from "./_pending.js";

const STEP_MS = 250;
const MIN_TOTAL_MS = 2000;

// Agent cards (one document each). `steps` = trace step names feeding the card.
const AGENTS = [
  { key: "form", title: "Déclaration", desc: "Date, type d'événement et montant déclarés", spot: "form-agent", steps: ["form_agent"] },
  { key: "image", title: "Photos", desc: "Véhicule confirmé, zones abîmées repérées", spot: "image-agent", steps: ["image_agent"] },
  { key: "doc", title: "Devis", desc: "Montant, date et zone lus (même scanné)", spot: "document-agent", steps: ["document_agent"] },
  { key: "contract", title: "Contrat", desc: "Garanties, période et franchise du contrat", spot: "contract-agent", steps: ["policy_loader", "contract_reasoner_rag"] },
  { key: "audio", title: "Audio", desc: "Déclaration orale transcrite et comparée", spot: "form-agent", steps: ["audio_agent"], audioOnly: true },
];
// Checks, in pipeline order. "citations" has no trace step: it is checked on the final decision.
const CHECKS = [
  { key: "consistency", title: "Cohérence entre pièces", desc: "Dates, montants et zones comparés", steps: ["consistency_auditor"] },
  { key: "fraud", title: "Score de risque", desc: "Signaux expliqués, seuil de revue 0,55", steps: ["fraud_aggregator"] },
  { key: "arbiter", title: "Arbitre aveugle", desc: "Décide uniquement à partir des preuves, sans voir les fichiers", steps: ["blind_arbiter"] },
  { key: "citations", title: "Vérification des citations", desc: "Chaque preuve citée doit exister dans le dossier", steps: [] },
];
const INTAKE = "intake_validation";

const noteMap = (step) => Object.fromEntries((step?.notes || []).map((n) => String(n).split("=")).filter((p) => p.length >= 2).map(([k, ...v]) => [k, v.join("=")]));

function fmtMs(ms) {
  const v = Number(ms);
  if (!Number.isFinite(v)) return "";
  if (v < 1) return "< 1 ms";
  return v < 1000 ? `${Math.round(v)} ms` : `${fmtNum(v / 1000, 1)} s`;
}

const plural = (n, one, many) => `${n} ${n > 1 ? many : one}`;

/** Citations of the decision that point to something real in the evidence store. */
function citationStats(result) {
  const dec = result?.decision || {};
  const ids = new Set((result?.evidence_store?.evidences || []).map((e) => e.evidence_id));
  const cits = dec.citations || [];
  const valid = cits.filter((c) => ids.has(c) || ids.has(`ev-contract-${String(c).toLowerCase()}`)).length;
  return { valid, total: cits.length };
}

function hasAudioAttachment(rec) {
  if ((rec?.previews || []).some((p) => p.kind === "audio")) return true;
  return (rec?.claim?.attachments || []).some((a) => /\.(wav|mp3|ogg|m4a)$/i.test(typeof a === "string" ? a : a?.path || ""));
}

/** Text + tone for an agent card once its trace steps are done. */
function agentOutcome(steps) {
  const evs = steps.reduce((n, s) => n + (s.produced_evidence_ids || []).length, 0);
  const errs = [...new Set(steps.flatMap((s) => s.error_states || []))];
  const bad = steps.some((s) => s.status !== "ok");
  const ms = steps.reduce((n, s) => n + Number(s.duration_ms || 0), 0);
  let text = evs ? plural(evs, "preuve", "preuves") : "Aucune preuve";
  const errLabel = errs.map((e) => ERROR_LABELS[e]).filter(Boolean)[0];
  if (errLabel) text += ` · ${errLabel}`;
  return { text, tone: bad || errLabel ? "warn" : evs ? "ok" : "muted", ms };
}

function checkOutcome(key, steps, data) {
  const result = data.result;
  const dec = result.decision || {};
  const step = steps[0];
  const n = noteMap(step);
  if (key === "consistency") {
    const issues = Number(n.issues || 0);
    return issues ? { text: `${plural(issues, "incohérence relevée", "incohérences relevées")}`, tone: "warn" }
      : { text: "Aucune contradiction", tone: "ok" };
  }
  if (key === "fraud") {
    const s = Number(n.score ?? dec.fraud_score ?? 0);
    const word = s >= 0.55 ? "élevé" : s >= 0.3 ? "modéré" : "faible";
    return { text: `${fmtNum(s)} · ${word}`, tone: s >= 0.55 ? "fraud" : s >= 0.3 ? "warn" : "ok" };
  }
  if (key === "arbiter") {
    const st = statusOf(dec);
    const amount = dec.decision === "covered" ? ` · ${fmtEur(dec.eligible_amount_eur)}` : "";
    const verified = data.blind_arbiter_verified === false ? " (à confirmer)" : "";
    return { text: `${st.label}${amount}${verified}`, tone: st.tone === "covered" ? "ok" : st.tone === "fraud" ? "fraud" : st.tone === "human" ? "warn" : "muted" };
  }
  if (key === "citations") {
    const { valid, total } = citationStats(result);
    return { text: `${valid} / ${total} valides`, tone: valid === total ? "ok" : "warn" };
  }
  const bad = step && step.status !== "ok";
  return { text: bad ? "Dégradé" : "Terminé", tone: bad ? "warn" : "ok" };
}

export async function render(root, ctx) {
  const rawId = ctx.params[0] || "";
  const isUpload = rawId === "upload";
  const job = isUpload ? getPending() : null;
  const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

  const timers = new Set();
  let alive = true;
  const later = (fn, ms) => { const t = setTimeout(() => { timers.delete(t); if (alive) fn(); }, ms); timers.add(t); };
  const clearTimers = () => { timers.forEach(clearTimeout); timers.clear(); };
  const cleanup = () => { alive = false; clearTimers(); };

  function showError(title, message, { retry = null } = {}) {
    root.innerHTML = `<div class="page page-analysis">
      <div class="card"><div class="state">
        <img src="${ILLU("error-file")}" alt="" />
        <h1 class="an-error-title">${esc(title)}</h1>
        <p>${esc(message)}</p>
        <div class="row an-error-actions">
          ${retry ? `<button type="button" class="btn btn-secondary" data-action="retry">${icon("refresh")}Réessayer</button>` : ""}
          <a class="btn btn-primary" href="#/new">${icon("plus")}Recommencer</a>
        </div>
      </div></div></div>`;
    if (retry) root.querySelector('[data-action="retry"]').addEventListener("click", retry);
  }

  if (isUpload && !job) {
    showError("Aucun dossier à analyser",
      "Les pièces déposées ne sont plus en mémoire (la page a sans doute été rechargée). Déposez-les à nouveau pour lancer l'analyse.");
    return cleanup;
  }

  // Which agents to show.
  let rec = null;
  if (!isUpload) {
    try { rec = await store.record(rawId); } catch (err) {
      showError("Impossible de charger ce dossier", err.message || String(err), { retry: () => ctx.navigate(`/analysis/${encodeURIComponent(rawId)}`) });
      return cleanup;
    }
    if (!alive) return cleanup;
    if (!rec) { showError("Dossier introuvable", `Aucun dossier ne porte le numéro ${rawId}.`); return cleanup; }
  }
  const withAudio = isUpload ? job.hasAudio : hasAudioAttachment(rec);
  const agents = AGENTS.filter((a) => !a.audioOnly || withAudio);
  let claimId = isUpload ? job.claimId : rawId;

  root.innerHTML = `<div class="page page-analysis">
    <header class="page-header an-header">
      <div>
        <p class="mono an-id" data-el="id">${esc(claimId)}</p>
        <h1 class="page-title" data-el="headline">Analyse du dossier en cours</h1>
        <p class="page-sub">Chaque agent lit une seule pièce. L'arbitre décide ensuite sans jamais voir les fichiers bruts.</p>
      </div>
      <button type="button" class="btn btn-secondary" data-el="replay" hidden>${icon("refresh")}Rejouer l'animation</button>
    </header>

    <div class="an-progress" role="progressbar" aria-label="Progression de l'analyse" aria-valuemin="0" aria-valuemax="100" data-el="bar">
      <div class="an-progress-fill is-indeterminate" data-el="fill"></div>
    </div>
    <p class="sr-only" aria-live="polite" data-el="live">Analyse en cours.</p>

    <section class="an-section" aria-labelledby="an-agents-title">
      <div class="an-section-head">
        <h2 class="an-h2" id="an-agents-title">1 · Lecture des pièces, en parallèle</h2>
        <span class="an-intake" data-el="intake"></span>
      </div>
      <div class="an-agents an-agents-${agents.length}">
        ${agents.map((a) => `<div class="card an-agent" data-agent="${a.key}">
          <img src="${SPOT(a.spot)}" alt="" width="64" height="64" />
          <h3 class="an-agent-title">${esc(a.title)}</h3>
          <p class="an-agent-desc">${esc(a.desc)}</p>
          <span class="an-badge is-running" data-badge><span class="spinner an-spin" aria-hidden="true"></span>Lecture…</span>
        </div>`).join("")}
      </div>
    </section>

    <section class="an-bottom">
      <div class="card an-checks">
        <div class="an-checks-head">
          <img src="${SPOT("arbiter")}" alt="" width="40" height="40" />
          <h2 class="an-h2">2 · Contrôles et décision, sur les preuves seulement</h2>
        </div>
        <ol class="an-check-list" role="list">
          ${CHECKS.map((c) => `<li class="an-check" data-check="${c.key}">
            <span class="an-check-dot" aria-hidden="true"></span>
            <span class="an-check-main"><span class="an-check-title">${esc(c.title)}</span><span class="an-check-desc">${esc(c.desc)}</span></span>
            <span class="an-check-status" data-status>En attente</span>
          </li>`).join("")}
        </ol>
      </div>

      <aside class="an-side">
        <div class="card an-side-card" data-el="side">
          <img src="${ILLU("analysis-running")}" alt="" />
          <p class="an-side-title" data-el="side-title">Les agents travaillent…</p>
          <p class="an-side-text" data-el="side-text">${isUpload ? "Envoi des pièces et analyse du dossier." : "Analyse du dossier officiel."}</p>
          <div data-el="outcome" hidden></div>
        </div>
        <div class="an-note">${icon("shield-check")}<span>Si une pièce est illisible ou un agent tombe en panne, l'analyse continue et le dossier part en revue humaine. Rien n'est payé automatiquement dans ce cas.</span></div>
      </aside>
    </section>
  </div>`;

  const page = root.querySelector(".page-analysis");
  const $ = (n) => page.querySelector(`[data-el="${n}"]`);

  function setAgent(key, state, text = "", ms = null) {
    const card = page.querySelector(`[data-agent="${key}"]`);
    if (!card) return;
    card.classList.toggle("is-done", state !== "running");
    card.classList.toggle("is-warn", state === "warn");
    const badge = card.querySelector("[data-badge]");
    badge.className = `an-badge is-${state}`;
    badge.innerHTML = state === "running"
      ? `<span class="spinner an-spin" aria-hidden="true"></span>Lecture…`
      : `${icon(state === "warn" ? "alert-triangle" : "check-circle", "icon icon-sm")}${esc(text)}${ms != null ? `<span class="an-ms">${esc(fmtMs(ms))}</span>` : ""}`;
  }
  function setCheck(key, state, text = "", ms = null, tone = "") {
    const li = page.querySelector(`[data-check="${key}"]`);
    if (!li) return;
    li.dataset.state = state;
    li.dataset.tone = tone;
    const dot = li.querySelector(".an-check-dot");
    dot.innerHTML = state === "done" ? icon(tone === "fraud" || tone === "warn" ? "alert-triangle" : "check-circle", "icon icon-sm")
      : state === "running" ? `<span class="spinner an-spin"></span>` : "";
    li.querySelector("[data-status]").innerHTML = state === "done"
      ? `${esc(text)}${ms != null ? `<span class="an-ms">${esc(fmtMs(ms))}</span>` : ""}`
      : state === "running" ? "En cours…" : "En attente";
  }
  function setProgress(pct) {
    const fill = $("fill");
    fill.classList.remove("is-indeterminate");
    fill.style.width = `${pct}%`;
    $("bar").setAttribute("aria-valuenow", String(Math.round(pct)));
  }

  function resetVisuals() {
    agents.forEach((a) => setAgent(a.key, "running"));
    CHECKS.forEach((c) => setCheck(c.key, "waiting"));
    $("intake").textContent = "";
    $("headline").textContent = "Analyse du dossier en cours";
    $("side-title").textContent = "Les agents travaillent…";
    $("outcome").hidden = true;
    $("outcome").innerHTML = "";
    $("replay").hidden = true;
    page.classList.remove("is-finished");
    setProgress(0);
  }

  function finish(data, realId) {
    const result = data.result;
    const dec = result.decision || {};
    const st = statusOf(dec);
    const { valid, total } = citationStats(result);
    const amount = dec.decision === "covered" ? fmtEur(dec.eligible_amount_eur) : null;
    page.classList.add("is-finished");
    setProgress(100);
    $("headline").textContent = "Analyse terminée";
    $("side-title").textContent = `Décision prête : ${st.label.toLowerCase()}${amount ? `, ${amount}` : ""}`;
    $("side-text").textContent = `Analyse réalisée en ${fmtMs(result.total_duration_ms)} par le système, sans appel payant.`;
    const reused = data.reused_document_of_claim_id;
    $("outcome").innerHTML = `
      <div class="an-outcome">
        ${statusChip(dec, { large: true })}
        <p class="an-outcome-head">${esc(st.headline || "")}</p>
        <dl class="an-outcome-facts">
          ${amount ? `<div><dt>Montant retenu</dt><dd>${esc(amount)}</dd></div>` : ""}
          <div><dt>Citations</dt><dd>${esc(`${valid}/${total} citations valides`)}</dd></div>
        </dl>
        ${reused ? `<p class="callout callout-info an-reused">${icon("info", "icon icon-sm")}<span>Le même devis a déjà été déposé dans le dossier ${esc(reused)} : à vérifier.</span></p>` : ""}
        <a class="btn btn-primary" href="#/claim/${encodeURIComponent(realId)}" data-el="cta">Voir la décision ${icon("chevron-right")}</a>
      </div>`;
    $("outcome").hidden = false;
    $("replay").hidden = false;
    $("live").textContent = `Analyse terminée : ${st.label}${amount ? `, ${amount}` : ""}. ${valid} citations valides sur ${total}.`;
  }

  /** Animate the real trace, step by step, then show the outcome. */
  function play(data, realId) {
    clearTimers();
    resetVisuals();
    const trace = data.result?.trace || [];
    const byName = new Map(trace.map((s) => [s.step_name, s]));
    const agentFor = (name) => agents.find((a) => a.steps.includes(name));
    const checkFor = (name) => CHECKS.find((c) => c.steps.includes(name));

    // Sequence = trace order (one event per agent card / check), then citations.
    const events = [];
    const seen = new Set();
    for (const s of trace) {
      if (s.step_name === INTAKE) { events.push({ kind: "intake", step: s }); continue; }
      const a = agentFor(s.step_name);
      if (a) {
        // Contract card closes on its last step.
        const last = [...a.steps].reverse().find((n) => byName.has(n));
        if (s.step_name === last && !seen.has(a.key)) { seen.add(a.key); events.push({ kind: "agent", def: a }); }
        continue;
      }
      const c = checkFor(s.step_name);
      if (c && !seen.has(c.key)) { seen.add(c.key); events.push({ kind: "check", def: c }); }
    }
    agents.filter((a) => !seen.has(a.key)).forEach((a) => events.push({ kind: "agent", def: a, missing: true }));
    CHECKS.filter((c) => !seen.has(c.key)).forEach((c) => events.push({ kind: "check", def: c }));

    const per = reduceMotion ? 0 : Math.max(STEP_MS, Math.ceil(MIN_TOTAL_MS / Math.max(1, events.length)));

    const apply = (ev, i) => {
      if (ev.kind === "intake") {
        const bad = ev.step.status !== "ok";
        $("intake").innerHTML = `${icon(bad ? "alert-triangle" : "check-circle", "icon icon-sm")}Pièces reçues${bad ? " (avec réserve)" : " et contrôlées"} · ${esc(fmtMs(ev.step.duration_ms))}`;
        $("intake").dataset.tone = bad ? "warn" : "ok";
      } else if (ev.kind === "agent") {
        const steps = ev.def.steps.map((n) => byName.get(n)).filter(Boolean);
        if (!steps.length) { setAgent(ev.def.key, "muted", "Non exécuté"); }
        else {
          const o = agentOutcome(steps);
          setAgent(ev.def.key, o.tone === "warn" ? "warn" : o.tone === "muted" ? "muted" : "ok", o.text, o.ms);
        }
      } else {
        const steps = ev.def.steps.map((n) => byName.get(n)).filter(Boolean);
        const o = checkOutcome(ev.def.key, steps, data);
        const ms = steps.length ? steps.reduce((n, s) => n + Number(s.duration_ms || 0), 0) : null;
        setCheck(ev.def.key, "done", o.text, ms, o.tone);
        // the next check (if any) starts running
        const next = events.slice(i + 1).find((e) => e.kind === "check");
        if (next && per) setCheck(next.def.key, "running");
      }
      setProgress(((i + 1) / events.length) * 100);
    };

    if (!per) {
      events.forEach(apply);
      finish(data, realId);
      return;
    }
    events.forEach((ev, i) => later(() => apply(ev, i), per * (i + 1)));
    later(() => finish(data, realId), per * (events.length + 1));
  }

  // ----- Run -----
  async function run() {
    let data;
    let realId = claimId;
    try {
      if (isUpload) {
        if (!job.promise) {
          job.promise = api.uploadClaim(job.formData).then((resp) => ({ resp, id: store.saveUpload(resp) }));
        }
        const out = await job.promise;
        data = out.resp;
        realId = out.id;
      } else {
        data = await store.result(rawId);
      }
    } catch (err) {
      if (isUpload) job.promise = null; // allow "Réessayer" to resend
      if (!alive) return;
      showError("L'analyse n'a pas pu aboutir", err?.message || String(err), { retry: () => ctx.navigate(`/analysis/${encodeURIComponent(rawId)}`) });
      return;
    }
    if (!alive) return;
    if (!data?.result) {
      showError("Réponse incomplète du serveur", "Le résultat de l'analyse est vide. Recommencez le dépôt.");
      return;
    }
    if (isUpload) {
      clearPending();
      claimId = realId;
      $("id").textContent = realId;
      // Make reloads and "back" land on the real claim (no hashchange → no re-render).
      try { history.replaceState(null, "", `#/analysis/${encodeURIComponent(realId)}`); } catch (_) { /* ignore */ }
    }
    $("replay").onclick = () => play(data, realId);
    play(data, realId);
  }

  run();
  return cleanup;
}
