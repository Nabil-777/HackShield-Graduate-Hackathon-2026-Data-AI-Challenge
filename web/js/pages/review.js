import { api } from "../core/api.js";
import { store } from "../core/store.js";
import { chip, emptyState, errorState, esc, evPill, fmtDate, fmtTime, icon, loadingState, riskBar, statusChip } from "../core/ui.js";
import { decisionExplanation, decisionReasons } from "./claim-detail.js";

const actions = [
  ["Valider le paiement", "Confirmer le montant après vérification des pièces."],
  ["Demander une pièce", "Préciser la pièce nécessaire pour poursuivre l’examen."],
  ["Transmettre à l’enquête", "Confier les incohérences à un spécialiste."],
  ["Refuser (motif contractuel)", "Indiquer la clause du contrat qui justifie le refus."],
];
const auditLink = `<a class="btn btn-secondary" href="${esc(api.auditLogUrl)}">${icon("download")} Exporter le journal d’audit</a>`;
const reviewUrl = (id) => id ? `#/review/${encodeURIComponent(id)}` : "#/review";
const detailUrl = (id) => `#/claim/${encodeURIComponent(id)}?tab=decision`;

function timestamp(date) {
  if (!date) return "";
  const time = fmtTime(date);
  return `<time datetime="${esc(date)}">${esc(fmtDate(date))}${time ? ` à ${esc(time)}` : ""}</time>`;
}

function queueItem(record, selectedId, entry) {
  const { claim_id: id, data } = record;
  const { decision } = data.result;
  return `<li>
    <a class="review-queue-item" href="${esc(reviewUrl(id))}"${id === selectedId ? ' aria-current="page"' : ""}>
      <div class="row-between review-wrap">
        <strong class="mono">${esc(id)}</strong>${statusChip(decision)}
      </div>
      <p>${esc(decisionExplanation(data.result))}</p>
      <div class="row-between review-wrap">
        <span class="row small muted">Risque ${decision.fraud_score == null ? "—" : riskBar(decision.fraud_score)}</span>
        ${entry ? `<span class="row review-wrap small">${chip("Traité", "covered", "check-circle")}
          ${timestamp(entry.recorded_at_utc)}</span>` : ""}
      </div>
    </a>
  </li>`;
}

function reviewForm() {
  return `<form class="review-form" novalidate>
    <fieldset aria-describedby="review-action-error">
      <legend>Votre décision</legend>
      <div class="review-actions">${actions.map(([action, hint]) =>
        `<label class="review-action">
          <input type="radio" name="action" value="${esc(action)}" required>
          <span><strong>${esc(action)}</strong><span class="small muted">${esc(hint)}</span></span>
        </label>`
      ).join("")}</div>
      <p id="review-action-error" class="review-validation" role="alert" hidden></p>
    </fieldset>
    <label class="field" for="review-notes">
      <span class="field-label">Motif obligatoire</span>
      <textarea class="textarea" id="review-notes" name="notes" rows="4" required minlength="10" maxlength="500"
        aria-describedby="review-notes-hint review-notes-error"></textarea>
      <span id="review-notes-hint" class="hint">De 10 à 500 caractères. Ce motif sera enregistré dans le journal.</span>
      <span id="review-notes-error" class="review-validation" role="alert" hidden></span>
    </label>
    <p class="review-validation" data-review-error role="alert" hidden></p>
    <div class="review-submit">
      <button type="submit" class="btn btn-primary">${icon("check-circle")} Enregistrer la décision</button>
    </div>
  </form>`;
}

function selectedClaim(record, saved, nextId) {
  const { claim_id: id, data } = record;
  const { result } = data;
  const reasons = decisionReasons(result);
  const ids = new Set((result.evidence_store?.evidences || []).map((ev) => ev.evidence_id));
  return `<section class="card card-pad review-selected" aria-labelledby="review-selection-title">
    <div class="row-between review-wrap">
      <div class="row review-wrap">
        <span class="small mono muted">${esc(id)}</span>${statusChip(result.decision)}
      </div>
      <a class="btn btn-ghost" href="${esc(detailUrl(id))}">Ouvrir le dossier ${icon("chevron-right")}</a>
    </div>
    <h2 id="review-selection-title">${esc(decisionExplanation(result))}</h2>
    ${reasons.length ? `<ul class="review-reasons">${reasons.map((reason) =>
      `<li><strong>${esc(reason.title)}</strong><p>${esc(reason.text)}</p>
        <div class="review-pills">${[...new Set(reason.ids)].filter((evId) => ids.has(evId)).map((evId) => evPill(evId)).join("")}</div></li>`
    ).join("")}</ul>` : ""}
    ${saved ? `<div class="callout callout-covered review-saved">
      ${icon("check-circle")}
      <div role="status" tabindex="-1" data-review-saved>
        <strong>Décision enregistrée · ${esc(saved.action)}</strong>
        <p class="small">${timestamp(saved.recorded_at_utc)}</p>
        ${saved.notes ? `<p class="review-saved-notes">${esc(saved.notes)}</p>` : ""}
      </div>
      <a class="btn btn-primary" href="${esc(reviewUrl(nextId))}">${nextId ? "Dossier suivant" : "Terminer"} ${icon("chevron-right")}</a>
    </div>` : reviewForm()}
  </section>`;
}

export async function render(root, ctx) {
  const [requested] = ctx.params;
  root.innerHTML = `<div class="page page-review">
    <header class="page-header">
      <div><h1 class="page-title">File de revue</h1>
        <p class="page-sub">Chaque décision de revue et son motif sont enregistrés dans le journal d’audit.</p></div>
      <div data-review-count></div>
    </header>
    <div data-review-content>${loadingState("Chargement de la file de revue…")}</div>
  </div>`;

  const page = root.firstElementChild;
  const content = page.querySelector("[data-review-content]");
  const count = page.querySelector("[data-review-count]");
  let queue;
  let latest;
  try {
    const [records, audit] = await Promise.all([store.all(), store.reviewDecisions()]);
    queue = records.filter(({ data }) => ["human_review", "fraud_review"].includes(data?.result?.decision?.route))
      .sort((a, b) => b.data.result.decision.fraud_score - a.data.result.decision.fraud_score);
    latest = new Map(Object.entries(audit.latest_by_claim || {}));
  } catch (err) {
    content.innerHTML = errorState(err);
    content.querySelector('[data-action="retry"]').addEventListener("click", () => ctx.navigate(reviewUrl(requested)));
    return;
  }

  let selected;
  let selectedId = requested;
  function showQueue() {
    const pending = queue.filter(({ claim_id }) => !latest.has(claim_id));
    selected = selectedId ? queue.find(({ claim_id }) => claim_id === selectedId) : pending[0];
    const remaining = pending.length;
    count.innerHTML = chip(`${remaining} dossier${remaining > 1 ? "s" : ""} en attente`, remaining ? "human" : "info", "clock");

    if (!selected) {
      const state = requested ? {
        title: "Ce dossier ne figure pas dans la file de revue",
        text: "Retrouvez les dossiers qui nécessitent une décision dans la file de revue.",
        action: '<a class="btn btn-secondary" href="#/review">Revenir à la file de revue</a>',
      } : {
        title: "Aucun dossier en attente",
        text: queue.length ? "Toutes les décisions de revue sont enregistrées." : "Les dossiers qui nécessitent une décision apparaîtront ici.",
        action: auditLink,
      };
      content.innerHTML = `<section class="card">${emptyState({ img: "empty-queue", ...state })}</section>`;
      return;
    }

    const saved = latest.get(selected.claim_id);
    const next = pending.find((record) => record.claim_id !== selected.claim_id);
    content.innerHTML = `<div class="review-columns">
      <section class="card review-queue" aria-label="Dossiers à examiner">
        <ul>${queue.map((record) => queueItem(record, selected.claim_id, latest.get(record.claim_id))).join("")}</ul>
      </section>
      ${selectedClaim(selected, saved, next?.claim_id)}
    </div>`;
  }

  showQueue();
  content.addEventListener("click", (event) => {
    const proof = event.target.closest("[data-ev]");
    if (proof && selected) ctx.navigate(`${detailUrl(selected.claim_id)}&ev=${encodeURIComponent(proof.dataset.ev)}`);
  });

  let saving = false;
  content.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!selected || saving) return;

    const { claim_id: claimId, data } = selected;
    if (latest.has(claimId)) return;
    const form = event.target;
    const action = form.querySelector('input[name="action"]:checked')?.value;
    const notes = form.elements.notes;
    const reason = notes.value.trim();
    const notesError = form.querySelector("#review-notes-error");
    const actionError = form.querySelector("#review-action-error");
    const error = form.querySelector("[data-review-error]");

    const notesInvalid = reason.length < 10 || reason.length > 500;
    notesError.textContent = notesInvalid ? "Saisissez un motif de 10 à 500 caractères." : "";
    notesError.hidden = !notesInvalid;
    notes.setAttribute("aria-invalid", String(notesInvalid));
    actionError.textContent = action ? "" : "Choisissez une décision.";
    actionError.hidden = Boolean(action);
    error.hidden = true;
    if (notesInvalid || !action) {
      (notesInvalid ? notes : form.querySelector("input")).focus();
      return;
    }

    saving = true;
    const submit = form.querySelector('button[type="submit"]');
    submit.disabled = true;
    submit.textContent = "Enregistrement…";
    form.setAttribute("aria-busy", "true");
    try {
      const out = await store.recordDecision({ claimId, action, notes: reason, data });
      if (!out.entry?.recorded_at_utc) throw new Error("La confirmation du serveur est incomplète.");
      latest.set(claimId, out.entry);
      if (!page.isConnected) return;
      // Keep the entry visible while updating the queue and its pending count.
      selectedId = claimId;
      if (!requested) history.replaceState(null, "", reviewUrl(claimId));
      showQueue();
      content.querySelector("[data-review-saved]")?.focus();
    } catch (_) {
      error.textContent = "L’enregistrement a échoué. Réessayez dans quelques instants.";
      error.hidden = false;
      submit.disabled = false;
      submit.innerHTML = `${icon("check-circle")} Enregistrer la décision`;
      form.removeAttribute("aria-busy");
    } finally {
      saving = false;
    }
  });
}
