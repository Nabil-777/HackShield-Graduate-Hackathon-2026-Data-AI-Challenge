import { api } from "../core/api.js";
import { store } from "../core/store.js";
import {
  ERROR_LABELS,
  chip,
  emptyState,
  errorState,
  esc,
  fmtEur,
  icon,
  loadingState,
  statusChip,
} from "../core/ui.js";

const PERTURBATIONS = [
  {
    key: "drop_doc",
    label: "Retirer le devis",
    hint: "La pièce obligatoire disparaît du dossier",
  },
  {
    key: "corrupt_pdf",
    label: "PDF corrompu",
    hint: "Un devis illisible remplace ou complète les pièces",
  },
  {
    key: "blur_image",
    label: "Photo floue",
    hint: "Une image trop floue rend la zone inexploitable",
  },
  {
    key: "hallucinate_llm",
    label: "Citation inventée par l'IA",
    hint: "L'explication tente de citer ev-invented-999",
  },
];

const ROUTE_LABELS = {
  automatic: "Traitement automatique",
  human_review: "Revue humaine (C-03)",
  fraud_review: "Vérification renforcée (C-04)",
};

const PERTURBATION_EXPLANATIONS = {
  "Devis supprime": "Le devis de réparation a été retiré du dossier avant analyse.",
  "PDF corrompu injecte": "Un fichier PDF corrompu et illisible a été injecté dans les pièces.",
  "Photo floue injectee": "Une photo volontairement floue a remplacé les clichés d'origine.",
  "Hallucination LLM simulee (ev-invented-999)":
    "Une citation inventée (ev-invented-999) a été injectée dans l'explication générée.",
};

const ERROR_EXPLANATIONS = {
  missing_required_document:
    "Une pièce obligatoire manque : le dossier passe en revue humaine (C-03), jamais en fraude.",
  invalid_input:
    "Un fichier reçu est invalide ou illisible : traitement automatique suspendu pour vérification.",
  low_quality:
    "La photo est trop floue : aucune zone de dommage n'est inventée, nouvelle photo demandée.",
  extraction_failed:
    "La lecture d'une pièce a échoué proprement : les autres vérifications restent intactes.",
  model_unavailable:
    "Un module est indisponible : repli local sécurisé activé sans blocage.",
  citation_invalid:
    "La citation inventée a été détectée et bloquée avant toute validation.",
  needs_human_review:
    "La décision automatique est bloquée : un gestionnaire humain prend le relais.",
};

function routeText(dec) {
  if (!dec) return "—";
  return ROUTE_LABELS[dec.route] || dec.route;
}

function amountText(dec) {
  if (!dec) return "—";
  if (dec.decision === "covered" && dec.route === "automatic") {
    return fmtEur(dec.eligible_amount_eur);
  }
  if (dec.route === "human_review" || dec.route === "fraud_review") {
    return `${fmtEur(dec.eligible_amount_eur)} · en attente`;
  }
  return fmtEur(dec.eligible_amount_eur);
}

function buildReactionLog(stressRes) {
  const res = stressRes.result || {};
  const dec = res.decision || {};
  const items = [];

  for (const pert of stressRes.active_perturbations || []) {
    items.push({
      word: "Panne injectée",
      tone: "info",
      iconName: "lab",
      text: PERTURBATION_EXPLANATIONS[pert] || pert,
    });
  }

  for (const err of dec.error_states || []) {
    const label = ERROR_LABELS[err] || err;
    const tone = err === "citation_invalid" ? "fraud" : err === "needs_human_review" ? "human" : "human";
    const iconName =
      err === "citation_invalid"
        ? "shield-check"
        : err === "needs_human_review"
          ? "user-check"
          : "alert-triangle";
    items.push({
      word: label,
      tone,
      iconName,
      text: ERROR_EXPLANATIONS[err] || `État signalé : ${label}.`,
    });
  }

  const regens = Number(res.regenerations || 0);
  if (regens > 0) {
    items.push({
      word: `${regens} régénération${regens > 1 ? "s" : ""}`,
      tone: "covered",
      iconName: "refresh",
      text: `L'explication fautive a été rejetée puis régénérée (${regens} fois) uniquement avec des preuves réelles.`,
    });
  } else {
    items.push({
      word: "0 régénération",
      tone: "info",
      iconName: "check-circle",
      text: "Aucune régénération nécessaire : toutes les références citées étaient déjà valides.",
    });
  }

  const precondOk = Boolean(stressRes.citation_preconditions_met);
  items.push({
    word: precondOk ? "Preuves vérifiées" : "Preuves incomplètes",
    tone: precondOk ? "covered" : "human",
    iconName: precondOk ? "check-circle" : "alert-triangle",
    text: precondOk
      ? `${(dec.citations || []).length} citation(s) vérifiée(s) : chaque preuve citée existe et satisfait les préconditions.`
      : "Les préconditions de citation n'étaient pas réunies ; le repli sécurisé a pris le relais.",
  });

  const blindOk = Boolean(stressRes.blind_arbiter_verified);
  items.push({
    word: blindOk ? "Arbitre aveugle vérifié" : "Isolation à vérifier",
    tone: blindOk ? "covered" : "fraud",
    iconName: blindOk ? "lock" : "alert-triangle",
    text: blindOk
      ? "Confirmé en direct : l'arbitre a produit exactement la même décision sans accéder aux fichiers bruts."
      : "La vérification d'isolation de l'arbitre aveugle a signalé un écart.",
  });

  return items;
}

function buildReliabilityTiles(metrics) {
  if (!metrics) return [];
  const unav = metrics.unavailability || {};
  const failureKeys = ["no_image", "no_document", "image_agent_crash", "document_agent_crash"];
  const failureCases = failureKeys.flatMap((k) => unav[k]?.cases || []);
  const autoPaidOnFailure = failureCases.filter(
    (c) => c.decision === "covered" && c.route === "automatic"
  ).length;

  const allUnavCases = Object.values(unav).flatMap((s) => s?.cases || []);
  const validCitationsOnFailure = allUnavCases.filter((c) => c.citations_valid).length;

  const relSteps = Object.values(metrics.agent_reliability?.hidden_test_primary || {});
  const totalStepErrors = relSteps.reduce((acc, s) => acc + Number(s.counts?.error || 0), 0);
  const nCases = Number(metrics.hidden_test_primary?.n_cases || 300);

  return [
    {
      value: failureCases.length ? String(autoPaidOnFailure) : "—",
      label: `paiement automatique après panne (${failureKeys.length} scénarios testés)`,
    },
    {
      value: allUnavCases.length ? `${validCitationsOnFailure} / ${allUnavCases.length}` : "—",
      label: "dossiers avec citations valides malgré une panne ou pièce absente",
    },
    {
      value: relSteps.length ? `${totalStepErrors} / ${nCases}` : "—",
      label: `plantage d'agent sur le test caché (${relSteps.length} étapes)`,
    },
  ];
}

export async function render(root) {
  root.innerHTML = `<div class="page page-lab">${loadingState("Préparation du laboratoire de robustesse…")}</div>`;

  let cases;
  let metrics = null;
  try {
    const [loadedCases, loadedMetrics] = await Promise.all([
      store.cases(),
      api.evalMetrics().catch(() => null),
    ]);
    cases = loadedCases;
    metrics = loadedMetrics;
  } catch (err) {
    root.innerHTML = `<div class="page page-lab">${errorState(err)}</div>`;
    root.querySelector('[data-action="retry"]')?.addEventListener("click", () => render(root));
    return;
  }

  if (!cases?.length) {
    root.innerHTML = `<div class="page page-lab">${emptyState({
      img: "error-file",
      title: "Aucun dossier officiel disponible",
      text: "Impossible de lancer les tests de robustesse sans les dossiers de référence.",
    })}</div>`;
    return;
  }

  const defaultCase = cases.find((c) => c.claim_id === "CLM-SYN-001") || cases[0];
  const state = {
    claimId: defaultCase.claim_id,
    perts: {
      drop_doc: false,
      corrupt_pdf: false,
      blur_image: false,
      hallucinate_llm: false,
    },
    baseline: null,
    stressRes: null,
    stressForPertsKey: "",
    running: false,
    error: null,
  };

  let alive = true;
  const pertsKey = () => JSON.stringify([state.claimId, state.perts]);
  const hasActiveSwitch = () => Object.values(state.perts).some(Boolean);

  function renderBaselineCard() {
    if (!state.baseline) {
      return `
        <div class="card lab-snap">
          <span class="eyebrow">Avant · sans panne</span>
          <div class="row muted small"><span class="spinner" aria-hidden="true"></span>Chargement de la référence…</div>
        </div>
      `;
    }
    const dec = state.baseline.result?.decision;
    return `
      <div class="card lab-snap">
        <span class="eyebrow">Avant · sans panne</span>
        <div>${statusChip(dec)}</div>
        <div class="lab-snap-amount">${esc(amountText(dec))}</div>
        <div class="lab-snap-row">
          <span>Orientation</span>
          <strong>${esc(routeText(dec))}</strong>
        </div>
        <div class="lab-snap-row">
          <span>Citations</span>
          <span>${esc((dec?.citations || []).length)} valides</span>
        </div>
      </div>
    `;
  }

  function renderAfterCard() {
    if (state.running) {
      return `
        <div class="card lab-snap">
          <span class="eyebrow">Après · test en cours</span>
          <div class="row muted small"><span class="spinner" aria-hidden="true"></span>Exécution avec pannes…</div>
        </div>
      `;
    }
    if (!hasActiveSwitch() || !state.stressRes) {
      return `
        <div class="card lab-snap">
          <span class="eyebrow">Après · avec pannes</span>
          <div>${chip("En attente de test", "info", "clock")}</div>
          <div class="lab-snap-amount muted">—</div>
          <p class="muted small" style="margin:0;">
            ${
              hasActiveSwitch()
                ? "Cliquez sur « Lancer le test » pour mesurer l'effet des pannes sélectionnées."
                : "Activez au moins une panne à gauche puis lancez le test."
            }
          </p>
        </div>
      `;
    }

    const dec = state.stressRes.result?.decision;
    const nPerts = (state.stressRes.active_perturbations || []).length;
    const isStale = state.stressForPertsKey !== pertsKey();
    const toneClass = dec?.route === "automatic" ? "is-protected" : "is-changed";

    return `
      <div class="card lab-snap ${toneClass}">
        <span class="eyebrow">Après · ${nPerts} panne${nPerts > 1 ? "s" : ""}</span>
        <div>${statusChip(dec)}</div>
        <div class="lab-snap-amount">${esc(amountText(dec))}</div>
        <div class="lab-snap-row">
          <span>Orientation</span>
          <strong>${esc(routeText(dec))}</strong>
        </div>
        <div class="lab-snap-row">
          <span>Citations</span>
          <span>${esc((dec?.citations || []).length)} valides</span>
        </div>
        ${isStale ? `<p class="lab-stale-note">Pannes modifiées : relancez le test pour actualiser.</p>` : ""}
      </div>
    `;
  }

  function renderReactionCard() {
    if (state.running) {
      return `<div class="card card-pad">${loadingState("Exécution du pipeline sous pannes…")}</div>`;
    }
    if (state.error) {
      return `<div class="card card-pad">${errorState(state.error)}</div>`;
    }
    if (!hasActiveSwitch()) {
      return `
        <div class="card card-pad">
          ${emptyState({
            img: "error-file",
            title: "Simulez une panne réelle pour tester les garde-fous",
            text: "Choisissez un dossier officiel et activez une ou plusieurs pannes à gauche (devis retiré, PDF corrompu, photo floue ou citation inventée) puis cliquez sur « Lancer le test ».",
          })}
        </div>
      `;
    }
    if (!state.stressRes) {
      return `
        <div class="card card-pad">
          ${emptyState({
            img: "error-file",
            title: "Prêt à lancer le test de robustesse",
            text: "Les pannes sélectionnées sont prêtes. Cliquez sur « Lancer le test » pour observer chaque étape de protection.",
          })}
        </div>
      `;
    }

    const logItems = buildReactionLog(state.stressRes);
    return `
      <div class="card">
        <div class="card-head">
          <h2 class="card-title">Ce que le système a fait</h2>
          <span class="small muted">${esc(state.claimId)}</span>
        </div>
        <div class="card-body">
          <div class="lab-log-list">
            ${logItems
              .map(
                (item) => `
              <div class="lab-log-item">
                <span class="lab-log-badge">${chip(item.word, item.tone, item.iconName)}</span>
                <span class="lab-log-text">${esc(item.text)}</span>
              </div>
            `
              )
              .join("")}
          </div>
        </div>
      </div>
    `;
  }

  function draw() {
    if (!alive) return;
    const activeRec = cases.find((c) => c.claim_id === state.claimId) || cases[0];
    const anyOn = hasActiveSwitch();
    const tiles = buildReliabilityTiles(metrics);

    root.innerHTML = `
      <div class="page page-lab stack">
        <header class="page-header">
          <div>
            <h1 class="page-title">Tests de robustesse</h1>
            <p class="page-sub">Cassez volontairement un dossier et vérifiez qu'une panne ne produit jamais ni paiement automatique injustifié ni citation inventée.</p>
          </div>
        </header>

        <div class="lab-layout">
          <section class="card card-pad stack" aria-label="Configuration du test">
            <div class="field">
              <span class="field-label">Dossier officiel testé</span>
              <div class="seg lab-case-seg" role="group" aria-label="Choix du dossier officiel">
                ${cases
                  .map(
                    (c) => `
                  <button type="button" data-case="${esc(c.claim_id)}" aria-pressed="${
                      c.claim_id === state.claimId
                    }" title="${esc(c.meta?.short_title || c.claim_id)}">
                    ${esc(c.claim_id)}
                  </button>
                `
                  )
                  .join("")}
              </div>
              <p class="lab-case-meta">${esc(activeRec.meta?.short_title || "")} — ${esc(activeRec.meta?.summary || "")}</p>
            </div>

            <div class="field">
              <span class="field-label">Pannes à injecter</span>
              <div class="lab-switches">
                ${PERTURBATIONS.map((p) => {
                  const on = Boolean(state.perts[p.key]);
                  return `
                    <button type="button" class="lab-switch" role="switch" aria-checked="${on}" data-pert="${esc(p.key)}">
                      <span class="lab-switch-track" aria-hidden="true"><span class="lab-switch-knob"></span></span>
                      <span class="lab-switch-text">
                        <span class="lab-switch-label">${esc(p.label)}</span>
                        <span class="lab-switch-hint">${esc(p.hint)}</span>
                      </span>
                    </button>
                  `;
                }).join("")}
              </div>
            </div>

            <div class="lab-actions">
              <button type="button" class="btn btn-primary" id="lab-run" ${
                state.running || !anyOn ? "disabled" : ""
              }>
                ${icon("lab")}Lancer le test
              </button>
              <button type="button" class="btn btn-secondary" id="lab-reset" ${
                state.running || !anyOn ? "disabled" : ""
              }>
                Tout réinitialiser
              </button>
            </div>
          </section>

          <section class="stack" aria-label="Résultats comparés">
            <div class="lab-compare">
              ${renderBaselineCard()}
              ${renderAfterCard()}
            </div>
            ${renderReactionCard()}
          </section>
        </div>

        ${
          tiles.length
            ? `
          <section class="grid grid-3" aria-label="Fiabilité mesurée sur le banc de test">
            ${tiles
              .map(
                (t) => `
              <div class="card kpi">
                <div class="kpi-value">${esc(t.value)}</div>
                <div class="kpi-sub">${esc(t.label)}</div>
              </div>
            `
              )
              .join("")}
          </section>
        `
            : ""
        }
      </div>
    `;

    root.querySelectorAll("[data-case]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextId = btn.dataset.case;
        if (!nextId || nextId === state.claimId || state.running) return;
        state.claimId = nextId;
        state.baseline = null;
        state.stressRes = null;
        state.error = null;
        draw();
        loadBaseline(nextId);
      });
    });

    root.querySelectorAll("[data-pert]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (state.running) return;
        const key = btn.dataset.pert;
        state.perts[key] = !state.perts[key];
        if (!hasActiveSwitch()) {
          state.stressRes = null;
          state.error = null;
        }
        draw();
      });
    });

    root.querySelector("#lab-run")?.addEventListener("click", runStressTest);
    root.querySelector("#lab-reset")?.addEventListener("click", () => {
      if (state.running) return;
      for (const p of PERTURBATIONS) state.perts[p.key] = false;
      state.stressRes = null;
      state.error = null;
      draw();
    });
    root.querySelector('[data-action="retry"]')?.addEventListener("click", runStressTest);
  }

  async function loadBaseline(claimId) {
    try {
      const res = await store.result(claimId);
      if (!alive || state.claimId !== claimId) return;
      state.baseline = res;
      draw();
    } catch (err) {
      if (!alive || state.claimId !== claimId) return;
      state.error = err;
      draw();
    }
  }

  async function runStressTest() {
    if (state.running || !hasActiveSwitch()) return;
    const reqKey = pertsKey();
    const targetClaim = state.claimId;
    const targetPerts = { ...state.perts };
    state.running = true;
    state.error = null;
    draw();
    try {
      const res = await store.stress(targetClaim, targetPerts);
      if (!alive) return;
      state.stressRes = res;
      state.stressForPertsKey = reqKey;
    } catch (err) {
      if (!alive) return;
      state.error = err;
    } finally {
      if (alive) {
        state.running = false;
        draw();
      }
    }
  }

  draw();
  loadBaseline(state.claimId);

  return () => {
    alive = false;
  };
}
