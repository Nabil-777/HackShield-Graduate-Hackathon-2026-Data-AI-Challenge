import { api } from "../core/api.js";
import { errorState, esc, fmtEur, fmtNum, fmtPct, icon, loadingState } from "../core/ui.js";

const PLOT_FILES = [
  { file: "confusion_matrices.png", title: "Matrices de confusion" },
  { file: "fraud_pr_threshold_curve.png", title: "Courbe précision-rappel et seuil" },
  { file: "fraud_score_histogram.png", title: "Distribution des scores de fraude" },
  { file: "vehide_results.png", title: "Entraînement vision VehiDE" },
  { file: "vehide_MaskPR_curve.png", title: "Précision-rappel masques VehiDE" },
  { file: "vehide_confusion_matrix_normalized.png", title: "Matrice normalisée vision VehiDE" },
];

const HIST_CAP = 40;

function computeCountsAtBin(dist, k) {
  const g = dist.counts?.genuine || [];
  const f = dist.counts?.fraud || [];
  const sum = (arr, from, to) => arr.slice(from, to).reduce((a, b) => a + Number(b || 0), 0);
  const tp = sum(f, k);
  const fp = sum(g, k);
  const fn = sum(f, 0, k);
  const tn = sum(g, 0, k);
  return { tp, fn, fp, tn };
}

function buildHistogramSvg(dist, k) {
  const g = dist.counts?.genuine || [];
  const f = dist.counts?.fraud || [];
  const edges = dist.bin_edges || [];
  const nBins = Math.max(1, Math.min(g.length, f.length));
  const threshold = edges[k] ?? k * 0.05;

  const W = 800;
  const H = 240;
  const padL = 44;
  const padR = 16;
  const padT = 28;
  const padB = 38;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const stepW = plotW / nBins;
  const barW = Math.max(4, (stepW - 6) / 2);

  const yTicks = [0, 20, HIST_CAP];
  const gridLines = yTicks
    .map((val) => {
      const y = padT + plotH - (val / HIST_CAP) * plotH;
      const label = val === HIST_CAP ? `${val}+` : String(val);
      return `
        <line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="var(--vc-border)" stroke-width="1" />
        <text x="${padL - 8}" y="${y + 4}" text-anchor="end" font-size="11" fill="var(--vc-text-3)">${esc(label)}</text>
      `;
    })
    .join("");

  const bars = [];
  for (let i = 0; i < nBins; i += 1) {
    const gCount = Number(g[i] || 0);
    const fCount = Number(f[i] || 0);
    const x0 = padL + i * stepW + 2;

    if (gCount > 0) {
      const h = Math.max(3, Math.round((Math.min(gCount, HIST_CAP) / HIST_CAP) * plotH));
      const y = padT + plotH - h;
      bars.push(
        `<rect x="${x0}" y="${y}" width="${barW}" height="${h}" rx="2" fill="var(--vc-info)" fill-opacity="0.55"><title>Honnêtes (${fmtNum(edges[i], 2)}–${fmtNum(edges[i + 1], 2)}) : ${gCount}</title></rect>`
      );
      if (gCount > HIST_CAP) {
        bars.push(
          `<text x="${x0 + barW / 2}" y="${padT - 6}" text-anchor="middle" font-size="11" font-weight="600" fill="var(--vc-ink)">↑${gCount}</text>`
        );
      }
    }

    if (fCount > 0) {
      const h = Math.max(3, Math.round((Math.min(fCount, HIST_CAP) / HIST_CAP) * plotH));
      const y = padT + plotH - h;
      const fx = x0 + barW + 2;
      bars.push(
        `<rect x="${fx}" y="${y}" width="${barW}" height="${h}" rx="2" fill="var(--vc-fraud-dot)"><title>Fraudes (${fmtNum(edges[i], 2)}–${fmtNum(edges[i + 1], 2)}) : ${fCount}</title></rect>`
      );
      if (fCount > HIST_CAP) {
        bars.push(
          `<text x="${fx + barW / 2}" y="${padT - 6}" text-anchor="middle" font-size="11" font-weight="600" fill="var(--vc-fraud)">↑${fCount}</text>`
        );
      }
    }
  }

  const xTicks = [0, 0.25, 0.5, 0.75, 1]
    .map((v) => {
      const x = padL + v * plotW;
      return `
        <line x1="${x}" y1="${padT + plotH}" x2="${x}" y2="${padT + plotH + 4}" stroke="var(--vc-border-strong)" stroke-width="1" />
        <text x="${x}" y="${padT + plotH + 18}" text-anchor="middle" font-size="11" fill="var(--vc-text-3)">${esc(fmtNum(v, v === 0 ? 0 : 2))}</text>
      `;
    })
    .join("");

  const tx = padL + (k / nBins) * plotW;
  const labelAnchor = k > 15 ? "end" : "start";
  const labelDx = k > 15 ? -6 : 6;

  return `
    <svg class="metrics-hist-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Histogramme des scores de fraude par classe avec seuil à ${esc(fmtNum(threshold, 2))}">
      ${gridLines}
      ${bars.join("")}
      <line x1="${padL}" y1="${padT + plotH}" x2="${W - padR}" y2="${padT + plotH}" stroke="var(--vc-border-strong)" stroke-width="1.5" />
      ${xTicks}
      <text x="${padL + plotW / 2}" y="${H - 4}" text-anchor="middle" font-size="11" fill="var(--vc-text-2)">Score de risque (0 à 1)</text>
      <text x="14" y="${padT + plotH / 2}" text-anchor="middle" font-size="11" fill="var(--vc-text-2)" transform="rotate(-90 14 ${padT + plotH / 2})">Dossiers</text>
      <line x1="${tx}" y1="${padT - 12}" x2="${tx}" y2="${padT + plotH + 4}" stroke="var(--vc-ink)" stroke-width="2" stroke-dasharray="4 3" />
      <text x="${tx + labelDx}" y="${padT + 8}" text-anchor="${labelAnchor}" font-size="12" font-weight="600" fill="var(--vc-ink)">Seuil ${esc(fmtNum(threshold, 2))}</text>
    </svg>
  `;
}

function buildBenchmarksTable(metrics) {
  const p = metrics.hidden_test_primary;
  const ood = metrics.ood_adversarial_25;
  const abl = metrics.ablations || {};
  const vh = metrics.vehide_vision;

  const rows = [
    {
      label: `Test caché · ${p.n_cases} dossiers`,
      acc: fmtPct(p.decision_accuracy, 1),
      f1: fmtNum(p.fraud_f1, 3),
      auc: fmtNum(p.fraud_roc_auc, 3),
      review: fmtPct(p.human_review_rate, 1),
      cites: fmtPct(p.citation_valid_rate, 0),
    },
  ];

  if (ood) {
    rows.push({
      label: `Cas pièges (OOD) · ${ood.n_cases} dossiers`,
      acc: fmtPct(ood.decision_accuracy, 1),
      f1: fmtNum(ood.fraud_f1, 3),
      auc: fmtNum(ood.fraud_roc_auc, 3),
      review: fmtPct(ood.human_review_rate, 1),
      cites: fmtPct(ood.citation_valid_rate, 0),
    });
  }

  if (abl.B_hybrid_calibrated_ml) {
    const ml = abl.B_hybrid_calibrated_ml;
    rows.push({
      label: `Variante ML calibré · ${ml.n_cases} dossiers`,
      acc: fmtPct(ml.decision_accuracy, 1),
      f1: fmtNum(ml.fraud_f1, 3),
      auc: fmtNum(ml.fraud_roc_auc, 3),
      review: fmtPct(ml.human_review_rate, 1),
      cites: fmtPct(ml.citation_valid_rate, 0),
    });
  }

  if (abl.C_fault_injection_citation_guard) {
    const fi = abl.C_fault_injection_citation_guard;
    rows.push({
      label: `Injection de fautes · ${fi.citation_regenerations} régénérations`,
      acc: fmtPct(fi.decision_accuracy, 1),
      f1: fmtNum(fi.fraud_f1, 3),
      auc: fmtNum(fi.fraud_roc_auc, 3),
      review: fmtPct(fi.human_review_rate, 1),
      cites: fmtPct(fi.citation_valid_rate, 0),
    });
  }

  if (vh) {
    const nVal = Number(vh.val_valid_images || vh.val_images || 0);
    rows.push({
      label: `Vision VehiDE · ${nVal.toLocaleString("fr-FR")} photos`,
      acc: `Boîtes mAP50 ${fmtNum(vh.box_mAP50, 2)}`,
      f1: `Masques ${fmtNum(vh.mask_mAP50, 2)}`,
      auc: "—",
      review: "—",
      cites: "—",
    });
  }

  return `
    <table class="table">
      <thead>
        <tr>
          <th scope="col">Jeu / Configuration</th>
          <th scope="col" class="num">Exactitude</th>
          <th scope="col" class="num">Fraude F1</th>
          <th scope="col" class="num">ROC-AUC</th>
          <th scope="col" class="num">Revue humaine</th>
          <th scope="col" class="num">Citations valides</th>
        </tr>
      </thead>
      <tbody>
        ${rows
          .map(
            (r) => `
          <tr>
            <th scope="row">${esc(r.label)}</th>
            <td class="num">${esc(r.acc)}</td>
            <td class="num">${esc(r.f1)}</td>
            <td class="num">${esc(r.auc)}</td>
            <td class="num">${esc(r.review)}</td>
            <td class="num">${esc(r.cites)}</td>
          </tr>
        `
          )
          .join("")}
      </tbody>
    </table>
  `;
}

export async function render(root) {
  root.innerHTML = `<div class="page page-metrics">${loadingState("Chargement des résultats d'évaluation…")}</div>`;

  let metrics;
  let dist;
  try {
    [metrics, dist] = await Promise.all([api.evalMetrics(), api.scoreDistribution()]);
  } catch (err) {
    root.innerHTML = `<div class="page page-metrics">${errorState(err)}</div>`;
    root.querySelector('[data-action="retry"]')?.addEventListener("click", () => render(root));
    return;
  }

  const p = metrics.hidden_test_primary || {};
  const ci = p.bootstrap_ci95 || {};
  const accCi = ci.decision_accuracy_ci95 || [];
  const edges = dist.bin_edges || [];
  const defaultThreshold = Number(dist.threshold ?? 0.55);
  let k = edges.findIndex((e) => Math.abs(Number(e) - defaultThreshold) < 1e-6);
  if (k < 1 || k > edges.length - 2) k = 11;

  const initialCounts = computeCountsAtBin(dist, k);
  const initialThreshold = Number(edges[k] ?? 0.55);

  root.innerHTML = `
    <div class="page page-metrics stack">
      <header class="page-header">
        <div>
          <h1 class="page-title">Évaluation</h1>
          <p class="page-sub">Sur ${esc(p.n_cases)} dossiers jamais vus, <strong>${esc(fmtPct(p.decision_accuracy, 1))}</strong> de bonnes décisions — mesuré sur test caché et suite adversariale.</p>
        </div>
        <a class="btn btn-primary" href="${esc(api.reportPdfUrl)}" target="_blank" rel="noopener">
          ${icon("download")}Télécharger le rapport PDF
        </a>
      </header>

      <section class="grid grid-4" aria-label="Indicateurs clés du test caché">
        <div class="card kpi">
          <div class="kpi-label">Décisions correctes</div>
          <div class="kpi-value">${esc(fmtPct(p.decision_accuracy, 1))}</div>
          <div class="kpi-sub">${
            accCi.length === 2
              ? `IC 95 % : ${esc(fmtPct(accCi[0], 1))} – ${esc(fmtPct(accCi[1], 1))}`
              : `N = ${esc(p.n_cases)}`
          }</div>
        </div>
        <div class="card kpi">
          <div class="kpi-label">Détection fraude (F1)</div>
          <div class="kpi-value">${esc(fmtNum(p.fraud_f1, 2))}</div>
          <div class="kpi-sub">Rappel ${esc(fmtPct(p.fraud_recall, 1))} · Précision ${esc(fmtPct(p.fraud_precision, 1))} · AUC ${esc(fmtNum(p.fraud_roc_auc, 3))}</div>
        </div>
        <div class="card kpi">
          <div class="kpi-label">Citations valides</div>
          <div class="kpi-value">${esc(fmtPct(p.citation_valid_rate, 0))}</div>
          <div class="kpi-sub">${esc(p.schema_errors)} erreur de schéma · préconditions ${esc(fmtPct(p.citation_precondition_support_rate, 0))}</div>
        </div>
        <div class="card kpi">
          <div class="kpi-label">Latence &amp; coût API</div>
          <div class="kpi-value">${esc(Math.round(Number(p.latency_mean_ms || 0)))} ms</div>
          <div class="kpi-sub">p95 ${esc(Math.round(Number(p.latency_p95_ms || 0)))} ms · ${esc(fmtEur(p.measured_api_cost_eur_per_claim))} / dossier</div>
        </div>
      </section>

      <section class="card card-pad stack" aria-label="Simulateur du seuil de revue fraude">
        <div class="metrics-slider-head">
          <div>
            <h2 class="card-title">Où placer le seuil d'alerte ?</h2>
            <p class="muted small" style="margin:4px 0 0;">Déplacez le curseur pour recalculer la détection sur les ${esc(dist.n_cases)} dossiers du test caché.</p>
          </div>
          <div class="field metrics-range-field">
            <label class="field-label" for="metrics-threshold">
              Seuil d'alerte : <span class="mono" id="metrics-threshold-val">${esc(fmtNum(initialThreshold, 2))}</span>
              <span class="muted small" style="font-weight:400;">(livré : ${esc(fmtNum(defaultThreshold, 2))})</span>
            </label>
            <input
              id="metrics-threshold"
              class="metrics-range"
              type="range"
              min="1"
              max="${esc(Math.max(1, edges.length - 2))}"
              step="1"
              value="${esc(k)}"
              aria-valuetext="Seuil ${esc(fmtNum(initialThreshold, 2))} : ${esc(initialCounts.tp)} détectés, ${esc(initialCounts.fp)} fausses alertes"
            />
          </div>
        </div>

        <div class="metrics-hist-wrap" id="metrics-hist">
          ${buildHistogramSvg(dist, k)}
        </div>

        <div class="metrics-legend">
          <span class="metrics-legend-item"><span class="metrics-swatch is-genuine" aria-hidden="true"></span>Dossiers honnêtes (${esc(dist.n_genuine)})</span>
          <span class="metrics-legend-item"><span class="metrics-swatch is-fraud" aria-hidden="true"></span>Dossiers avec anomalies (${esc(dist.n_fraud)})</span>
          <span class="metrics-legend-item"><span class="metrics-swatch is-threshold" aria-hidden="true"></span>Seuil sélectionné</span>
          <span>Barres plafonnées à ${HIST_CAP} pour la lisibilité</span>
        </div>

        <div class="grid grid-4" id="metrics-cm-tiles">
          <div class="metrics-cm-tile is-tp">
            <span class="metrics-cm-val" id="cm-tp">${esc(initialCounts.tp)}</span>
            <span class="metrics-cm-label">Détectés</span>
            <span class="metrics-cm-sub">envoyés en revue spécialisée</span>
          </div>
          <div class="metrics-cm-tile is-fn">
            <span class="metrics-cm-val" id="cm-fn">${esc(initialCounts.fn)}</span>
            <span class="metrics-cm-label">Manqués</span>
            <span class="metrics-cm-sub">non signalés à ce seuil</span>
          </div>
          <div class="metrics-cm-tile is-fp">
            <span class="metrics-cm-val" id="cm-fp">${esc(initialCounts.fp)}</span>
            <span class="metrics-cm-label">Fausses alertes</span>
            <span class="metrics-cm-sub">honnêtes vérifiés pour rien</span>
          </div>
          <div class="metrics-cm-tile is-tn">
            <span class="metrics-cm-val" id="cm-tn">${esc(initialCounts.tn)}</span>
            <span class="metrics-cm-label">Bien classés</span>
            <span class="metrics-cm-sub">honnêtes sans alerte</span>
          </div>
        </div>

        <p class="muted small" style="margin:0;">Une fausse alerte ne coûte qu'une vérification humaine : aucun dossier n'est refusé automatiquement sur ce score.</p>
      </section>

      <div class="metrics-mid">
        <section class="card">
          <div class="card-head">
            <h2 class="card-title">Résultats par jeu de test</h2>
          </div>
          <div class="metrics-table-scroll">
            ${buildBenchmarksTable(metrics)}
          </div>
        </section>

        <section class="card card-pad stack">
          <h2 class="card-title">Limites connues</h2>
          <ul class="metrics-limits-list">
            <li><strong>Terrain réel non encore mesuré à l'aveugle :</strong> le jeu de 300 dossiers est synthétique ; un kit de validation par des gestionnaires externes est prêt, pas encore annoté.</li>
            <li><strong>Panneaux carrosserie sur photos brutes :</strong> la vision classe le type de dommage sur VehiDE (2 322 photos), mais pas la zone exacte du véhicule sans angle connu.</li>
            <li><strong>Fraudes par collusion cohérente :</strong> lorsque toutes les pièces fournies concordent entre elles, aucun signal d'incohérence ne se déclenche (les 6 cas manqués).</li>
            <li><strong>Taux de revue humaine prudent :</strong> ${esc(fmtPct(p.human_review_rate, 1))} des dossiers vont en revue humaine et ${esc(fmtNum((initialCounts.fp / Math.max(1, dist.n_genuine)) * 100, 1))} % des honnêtes déclenchent une alerte à 0,55.</li>
            <li><strong>Devis &amp; audio :</strong> extraction mesurée sur 30 devis FR synthétiques (dont 5 scans OCR) ; audio limité à l'inspection WAV et transcript local sans moteur ASR.</li>
          </ul>
        </section>
      </div>

      <section class="card card-pad stack" aria-label="Graphiques d'évaluation">
        <div class="row-between">
          <h2 class="card-title">Graphiques générés par l'évaluation</h2>
          <a class="btn btn-secondary btn-sm" href="${esc(api.reportPdfUrl)}" target="_blank" rel="noopener">
            ${icon("download")}Rapport PDF complet
          </a>
        </div>
        <div class="metrics-plots-grid">
          ${PLOT_FILES.map(
            (pl) => `
            <a class="metrics-plot-card" href="${esc(api.evalPlotUrl(pl.file))}" target="_blank" rel="noopener">
              <img class="metrics-plot-thumb" src="${esc(api.evalPlotUrl(pl.file))}" alt="${esc(pl.title)}" loading="lazy" />
              <span class="metrics-plot-caption">
                <span>${esc(pl.title)}</span>
                ${icon("external", "icon icon-sm")}
              </span>
            </a>
          `
          ).join("")}
        </div>
      </section>
    </div>
  `;

  const rangeEl = root.querySelector("#metrics-threshold");
  const valEl = root.querySelector("#metrics-threshold-val");
  const histEl = root.querySelector("#metrics-hist");
  const tpEl = root.querySelector("#cm-tp");
  const fnEl = root.querySelector("#cm-fn");
  const fpEl = root.querySelector("#cm-fp");
  const tnEl = root.querySelector("#cm-tn");

  function updateThreshold() {
    const nextK = Number(rangeEl.value);
    const thr = Number(edges[nextK] ?? nextK * 0.05);
    const c = computeCountsAtBin(dist, nextK);
    const thrTxt = fmtNum(thr, 2);
    valEl.textContent = thrTxt;
    rangeEl.setAttribute("aria-valuetext", `Seuil ${thrTxt} : ${c.tp} détectés, ${c.fp} fausses alertes`);
    histEl.innerHTML = buildHistogramSvg(dist, nextK);
    tpEl.textContent = String(c.tp);
    fnEl.textContent = String(c.fn);
    fpEl.textContent = String(c.fp);
    tnEl.textContent = String(c.tn);
  }

  rangeEl?.addEventListener("input", updateThreshold);
  rangeEl?.addEventListener("change", updateThreshold);
}
