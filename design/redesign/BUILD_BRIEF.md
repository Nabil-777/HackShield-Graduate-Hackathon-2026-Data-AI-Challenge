# VeriClaim UI redesign — build brief (shared by every agent)

Repo root: this checkout. Branch: `ui-redesign`. Backend: FastAPI in `api/main.py` (serves `web/` at `/static/*`, `/` → `web/index.html`).
Run the app: `.venv/bin/uvicorn api.main:app --port <YOUR_PORT>` then open `http://localhost:<YOUR_PORT>/#/<page>`.

## What already exists (do NOT rewrite; you may only ADD small helpers if truly needed and say so in your report)
- `web/index.html` — shell: sidebar + `<main id="page">`; loads all css and `js/main.js` (ES modules, no build step, no framework, no npm).
- `web/css/tokens.css` — design tokens (colours, type, radius). `web/css/app.css` — shell + shared components:
  `.page .page-header .page-title .page-sub .crumbs .card .card-pad .card-head .card-title .card-body .eyebrow .muted .small
   .grid .grid-2/3/4 .stack .row .row-between .kpi(.kpi-label/.kpi-value/.kpi-sub) .chip(.chip-covered/-excluded/-human/-fraud/-info, .chip-lg)
   .ev-pill mark .risk .tabs/.tab[aria-selected] .seg>button[aria-pressed] .field .field-label .input .select .textarea .hint .source-badge
   .table(.is-link .num) .state .skeleton .spinner .callout(-info/-human/-fraud/-covered) .btn(.btn-primary/-secondary/-ghost/-sm) .icon`.
- `web/js/core/api.js` — every backend call (read the JSDoc for response shapes).
- `web/js/core/store.js` — cached data: `store.cases()`, `store.record(id)`, `store.result(id)`, `store.all()`, `store.stress(id, perturbations)`,
  `store.saveUpload(response)`, `store.reviewDecisions()`, `store.recordDecision({claimId, action, notes, data})`, `store.subscribe(fn)`.
- `web/js/core/ui.js` — `esc, icon(name), fmtEur, fmtPct, fmtNum, fmtDate, fmtTime, statusOf(dec), statusChip(dec), chip(text,tone,icon),
  riskBar(score), evPill(id), emptyState({img,title,text,action}), errorState(err), loadingState(text), toast(msg), ERROR_LABELS, CLAUSES, SOURCE_LABELS, ILLU(name), SPOT(name)`.
- `web/js/core/router.js` — hash routes. Page modules live in `web/js/pages/<name>.js` and export
  `async function render(root, ctx)` where `ctx = {params, query, navigate}`; return an optional cleanup function (clear timers/listeners).
  Routes: `#/home #/claims #/claim/<ID>?tab=… #/new #/analysis/<ID> #/review[/<ID>] #/lab #/metrics #/how`.
- Assets: icons sprite `web/assets/icons/sprite.svg` (use `icon("name")`), agent spots `web/assets/spots/*.svg`, illustrations `web/assets/illustrations/*.svg`.
- Old UI kept for reference at `web/legacy/` (`/static/legacy/index.html`). Its `app.js` has working logic you can port
  (verdict logic, "Que faire maintenant ?" `buildNextSteps`, fraud waterfall, counterfactuals, letter, evidence table, YOLO overlay preview, upload + autofill, metrics).
- Mockups (the approved design — follow them closely): `design/redesign/mockups/*.dc.html` (custom template format: read the HTML + the
  `renderVals()` data at the bottom; ignore the `{{ }}`/`sc-for` templating syntax itself). `DesignSystem.dc.html` = the rules.

## Rules (non-negotiable)
1. **Real data only.** Every number/case comes from the API. Never hard-code results that the API provides. No invented features.
2. **Answer first.** The top of each page says what matters in one sentence; details below or behind tabs.
3. **One primary action per screen** (`.btn-primary`); others are secondary/ghost.
4. **Plain French on screen.** Jargon (Noisy-OR, BM25, RRF, EvidenceStore, YOLO) only on "Comment ça marche" or in small secondary text.
5. **Never accuse.** fraud_review = "Vérification renforcée / incohérences à vérifier", never "fraude" as a verdict. The system never refuses for suspected fraud.
6. **Status = colour + icon + word** (use `statusChip` / `chip`). Brand vermilion `#E84A2F` is for the logo only.
7. **One-click proof.** Every claim/citation shown is clickable (`evPill`) and reveals the source excerpt with `<mark>` highlight.
8. **Every human decision has a reason and a trace** (required reason, saved via `store.recordDecision`, timestamp shown).
9. Accessible: semantic HTML, labels on inputs, `aria-*` on toggles/tabs, keyboard reachable, 44px targets, focus visible, `prefers-reduced-motion` respected.
10. Every async view has loading, empty and error states (use the ui.js helpers).
11. **Escape all dynamic text with `esc()`** before putting it in innerHTML.
12. Scope all page CSS under `.page-<name>` in `web/css/pages/<name>.css`. Reuse tokens (`var(--vc-…)`); no new colours.

## Ownership — touch ONLY your files
- Each agent owns specific `web/js/pages/*.js` + `web/css/pages/*.css`. Do not edit `index.html`, `core/*`, `app.css`, `tokens.css`,
  `api/main.py`, or other agents' pages. If you need a shared change, write it in your final report instead.
- Other agents are working in the same checkout at the same time. **Do not run `git commit`, `git stash`, `git checkout`, `git reset`
  or any command that changes other files.** Do not add AI attribution anywhere.
- Use your assigned port only; stop your server when done.

## Done = 
- `node --input-type=module --check < web/js/pages/<file>.js` passes for each file.
- You loaded each page in the running app and it renders with real data, no console errors, all interactions work.
- Final report: files changed, what works, anything not done, any shared change you need.
