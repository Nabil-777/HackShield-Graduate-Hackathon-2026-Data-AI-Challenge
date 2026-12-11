// Thin wrappers over the FastAPI backend (api/main.py). All return parsed JSON or throw ApiError.

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function request(url, options = {}) {
  let resp;
  try {
    resp = await fetch(url, options);
  } catch (err) {
    throw new ApiError("Le serveur ne répond pas. Vérifiez qu'il est lancé (make ui).", 0);
  }
  if (!resp.ok) {
    let detail = "";
    try {
      const body = await resp.json();
      detail = body.detail || body.error || "";
    } catch (_) { /* not JSON */ }
    throw new ApiError(detail ? String(detail) : `Erreur serveur (${resp.status})`, resp.status);
  }
  const type = resp.headers.get("content-type") || "";
  return type.includes("application/json") ? resp.json() : resp.text();
}

const json = (body) => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  /** [{claim_id, base_subdir, meta:{short_title, tag, summary}, claim, policy, previews:[{kind,name,url?,content?}]}] */
  casesPreview: () => request("/api/cases-preview"),

  /**
   * Run the full pipeline on an official case, optionally with perturbations.
   * perturbations: {drop_doc, corrupt_pdf, blur_image, hallucinate_llm}
   * → {result:{claim_id, evidence_store, decision, trace, letter_markdown, ...}, blind_arbiter_verified,
   *    citation_preconditions_met, active_perturbations:[str], counterfactuals:[...]}
   */
  evaluateScenario: ({ claim, base_subdir, perturbations = {}, fraud_scorer_mode = "noisy_or" }) =>
    request("/api/evaluate-scenario", json({ claim, base_subdir, fraud_scorer_mode, perturbations })),

  /** FormData with `files` → {extracted, source_file, extraction_method, estimated_amount_eur, estimate_date,
   *  suggested_incident_date, incident_type, zones, description} */
  extractPreview: (formData) => request("/api/extract-preview", { method: "POST", body: formData }),

  /** FormData with claim_id, policy_id, incident_date, incident_type, estimated_amount_eur, description, files
   *  → {result, blind_arbiter_verified, citation_preconditions_met, previews:[{kind,name,url,overlay_url?,detections?}],
   *     policy, claim, counterfactuals, reused_document_of_claim_id, session_memory} */
  uploadClaim: (formData) => request("/api/upload-claim", { method: "POST", body: formData }),

  /** {claim_id, action, notes, route, decision, fraud_score, reviewer?} → {status, entry:{recorded_at_utc,...}, total_entries} */
  recordReviewDecision: (payload) => request("/api/review-decision", json(payload)),
  /** → {entries:[...], latest_by_claim:{claim_id: entry}} */
  reviewDecisions: () => request("/api/review-decisions"),
  auditLogUrl: "/api/audit-log/export",

  sessionStatus: () => request("/api/session/status"),
  resetSessionMemory: () => request("/api/session/reset-memory", { method: "POST" }),

  /** results/eval/metrics.json (+ vehide_vision, sensitivity) */
  evalMetrics: () => request("/api/eval-metrics"),
  /** results/eval/fraud_score_distribution.json → {threshold, bin_edges[21], counts:{genuine[20], fraud[20]}, n_genuine, n_fraud} */
  scoreDistribution: () => request("/api/eval-score-distribution"),
  evalPlotUrl: (name) => `/api/eval-plot/${encodeURIComponent(name)}`,
  reportPdfUrl: "/api/report-pdf",
};
