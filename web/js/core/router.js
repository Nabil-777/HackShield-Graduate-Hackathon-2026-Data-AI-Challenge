// Hash router. Routes:
//   #/home  #/claims  #/claim/<CLAIM_ID>[?tab=...]  #/new  #/analysis/<CLAIM_ID>  #/review[/<CLAIM_ID>]
//   #/lab   #/metrics #/how
// Each page module exports: render(root, ctx) → optional cleanup function.
// ctx = { params: string[], query: URLSearchParams, navigate }
import { errorState } from "./ui.js";

const routes = new Map();
let cleanup = null;
let renderToken = 0;

export function register(name, loader, navKey = name) {
  routes.set(name, { loader, navKey });
}

export function navigate(path) {
  const target = path.startsWith("#") ? path : `#${path}`;
  if (location.hash === target) route();
  else location.hash = target;
}

function parse() {
  const raw = location.hash.replace(/^#\/?/, "") || "home";
  const [pathPart, queryPart = ""] = raw.split("?");
  const [name, ...params] = pathPart.split("/").filter(Boolean).map(decodeURIComponent);
  return { name: name || "home", params, query: new URLSearchParams(queryPart) };
}

function setActiveNav(navKey) {
  document.querySelectorAll("[data-nav]").forEach((a) => {
    if (a.dataset.nav === navKey && a.classList.contains("nav-link")) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
}

export async function route() {
  const { name, params, query } = parse();
  const entry = routes.get(name) || routes.get("home");
  const root = document.getElementById("page");
  const token = ++renderToken;

  if (typeof cleanup === "function") { try { cleanup(); } catch (e) { console.error(e); } }
  cleanup = null;
  setActiveNav(entry.navKey);
  root.innerHTML = "";
  root.className = "main";
  window.scrollTo(0, 0);

  try {
    const mod = await entry.loader();
    if (token !== renderToken) return;
    const result = await mod.render(root, { params, query, navigate });
    if (token !== renderToken) { if (typeof result === "function") result(); return; }
    cleanup = result;
    root.focus({ preventScroll: true });
  } catch (err) {
    console.error(err);
    if (token !== renderToken) return;
    root.innerHTML = `<div class="page">${errorState(err)}</div>`;
    root.querySelector('[data-action="retry"]')?.addEventListener("click", route);
  }
}

export function start() {
  window.addEventListener("hashchange", route);
  route();
}
