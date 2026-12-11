import { register, start } from "./core/router.js";
import { store } from "./core/store.js";

register("home", () => import("./pages/home.js"));
register("claims", () => import("./pages/claims.js"));
register("claim", () => import("./pages/claim-detail.js"), "claims");
register("new", () => import("./pages/new-claim.js"));
register("analysis", () => import("./pages/analysis.js"), "new");
register("review", () => import("./pages/review.js"));
register("lab", () => import("./pages/lab.js"));
register("metrics", () => import("./pages/metrics.js"));
register("how", () => import("./pages/how.js"));

// Sidebar badges: number of claims, and pending reviews (human/fraud route without a saved decision).
async function refreshBadges() {
  try {
    const [all, decisions] = await Promise.all([store.all(), store.reviewDecisions()]);
    const pending = all.filter((r) => {
      const route = r.data?.result?.decision?.route;
      return (route === "human_review" || route === "fraud_review") && !decisions.latest_by_claim?.[r.claim_id];
    }).length;
    document.getElementById("badge-claims").textContent = String(all.length);
    document.getElementById("badge-review").textContent = pending ? String(pending) : "";
  } catch (e) {
    console.warn("badges", e);
  }
}

store.subscribe(refreshBadges);
start();
refreshBadges();
