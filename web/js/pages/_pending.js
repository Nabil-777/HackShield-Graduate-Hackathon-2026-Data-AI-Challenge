// Hand-off between #/new and #/analysis/upload: the claim the user just submitted.
// Kept in memory only (FormData holds File objects, which can't be serialised) — a page reload clears it,
// and the analysis page then shows a "Recommencer" state.

let job = null;

/** @param {{formData: FormData, claimId: string, files: {name:string, kind:string}[], hasAudio: boolean}} data */
export function setPending(data) {
  job = { ...data, createdAt: Date.now() };
}

/** The pending job, or null. Does not clear it. */
export function getPending() {
  return job;
}

/** Remove the pending job (once its upload succeeded). */
export function clearPending() {
  job = null;
}
