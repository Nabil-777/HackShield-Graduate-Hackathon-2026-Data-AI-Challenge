// Shared in-memory data cache so pages don't refetch on every navigation.
// A "claim record" = { claim_id, meta, claim, policy, previews, base_subdir, origin: "official"|"upload",
//                      data: <evaluate-scenario / upload-claim response> | null }
import { api } from "./api.js";

const state = {
  cases: null,              // official cases from /api/cases-preview
  results: new Map(),       // claim_id → response of evaluateScenario (no perturbation) or uploadClaim
  uploads: new Map(),       // claim_id → claim record for user-uploaded claims (this browser session)
  pending: new Map(),       // de-dupe in-flight requests
  listeners: new Set(),
};

const UPLOAD_KEY = "vc.uploads.v1";

function persistUploads() {
  try {
    const arr = [...state.uploads.values()].map((r) => ({ ...r, data: r.data }));
    sessionStorage.setItem(UPLOAD_KEY, JSON.stringify(arr.slice(-8)));
  } catch (_) { /* quota — ignore, uploads stay in memory */ }
}

function restoreUploads() {
  try {
    const arr = JSON.parse(sessionStorage.getItem(UPLOAD_KEY) || "[]");
    for (const r of arr) {
      state.uploads.set(r.claim_id, r);
      if (r.data) state.results.set(r.claim_id, r.data);
    }
  } catch (_) { /* ignore */ }
}
restoreUploads();

function once(key, fn) {
  if (state.pending.has(key)) return state.pending.get(key);
  const p = fn().finally(() => state.pending.delete(key));
  state.pending.set(key, p);
  return p;
}

export const store = {
  /** Subscribe to data changes (e.g. sidebar badges). Returns unsubscribe. */
  subscribe(fn) { state.listeners.add(fn); return () => state.listeners.delete(fn); },
  emit() { state.listeners.forEach((fn) => { try { fn(); } catch (e) { console.error(e); } }); },

  async cases() {
    if (state.cases) return state.cases;
    return once("cases", async () => {
      state.cases = await api.casesPreview();
      return state.cases;
    });
  },

  /** Claim record (official or uploaded) without running the pipeline. */
  async record(claimId) {
    if (state.uploads.has(claimId)) return state.uploads.get(claimId);
    const cases = await this.cases();
    const c = cases.find((x) => x.claim_id === claimId);
    return c ? { ...c, origin: "official" } : null;
  },

  /** Pipeline result for a claim (cached). For official cases runs /api/evaluate-scenario without perturbation. */
  async result(claimId) {
    if (state.results.has(claimId)) return state.results.get(claimId);
    const rec = await this.record(claimId);
    if (!rec) throw new Error(`Dossier introuvable : ${claimId}`);
    return once(`result:${claimId}`, async () => {
      const data = await api.evaluateScenario({ claim: rec.claim, base_subdir: rec.base_subdir });
      state.results.set(claimId, data);
      this.emit();
      return data;
    });
  },

  /** All claims (official + uploaded) with their results. → [{...record, data}] */
  async all() {
    const cases = await this.cases();
    const official = await Promise.all(cases.map(async (c) => ({ ...c, origin: "official", data: await this.result(c.claim_id) })));
    const uploads = [...state.uploads.values()].map((u) => ({ ...u, data: state.results.get(u.claim_id) || u.data }));
    return [...uploads.reverse(), ...official];
  },

  /** Run an official case with perturbations (never cached — Lab page). */
  async stress(claimId, perturbations) {
    const rec = await this.record(claimId);
    return api.evaluateScenario({ claim: rec.claim, base_subdir: rec.base_subdir, perturbations });
  },

  /** Save an uploaded claim's response so Claims / ClaimDetail / Review can show it. Returns claim_id. */
  saveUpload(response, meta = {}) {
    const claimId = response.claim?.claim_id || response.result?.claim_id || `CLM-CUSTOM-${Date.now()}`;
    const rec = {
      claim_id: claimId,
      origin: "upload",
      meta: { short_title: meta.short_title || "Dossier déposé", tag: "Déposé", summary: response.claim?.incident?.description || "" },
      claim: response.claim,
      policy: response.policy,
      previews: response.previews || [],
      base_subdir: null,
      created_at: new Date().toISOString(),
      data: response,
    };
    state.uploads.set(claimId, rec);
    state.results.set(claimId, response);
    persistUploads();
    this.emit();
    return claimId;
  },

  /** Human review decisions (server-side audit log). → {entries, latest_by_claim} */
  async reviewDecisions() {
    try { return await api.reviewDecisions(); } catch (_) { return { entries: [], latest_by_claim: {} }; }
  },

  async recordDecision({ claimId, action, notes, data }) {
    const dec = data?.result?.decision || {};
    const out = await api.recordReviewDecision({
      claim_id: claimId,
      action,
      notes: notes || "",
      route: dec.route || "human_review",
      decision: dec.decision || "undetermined",
      fraud_score: Number(dec.fraud_score || 0),
    });
    this.emit();
    return out;
  },
};
