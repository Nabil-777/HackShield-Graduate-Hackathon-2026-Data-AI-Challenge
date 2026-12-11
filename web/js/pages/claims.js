import { store } from "../core/store.js";
import { emptyState, errorState, esc, fmtDate, fmtEur, icon, loadingState, riskBar, statusChip } from "../core/ui.js";

const filters = [
  ["all", "Tous"],
  ["review", "À traiter"],
  ["covered", "Couverts"],
  ["not_covered", "Non couverts"],
];

function filterKey(decision) {
  if (decision?.route === "human_review" || decision?.route === "fraud_review") return "review";
  return decision?.decision;
}

const searchable = (value) => String(value ?? "").normalize("NFD").replace(/\p{M}/gu, "").toLocaleLowerCase("fr");

function claimRow({ claim_id, claim, meta, data }) {
  const decision = data?.result?.decision;
  const href = `#/claim/${encodeURIComponent(claim_id)}`;
  return `<tr class="is-link">
    <td><a class="claims-dossier" href="${esc(href)}">
      <strong class="mono">${esc(claim_id)}</strong>
      <span>${esc(meta?.short_title || "Dossier")}</span>
    </a></td>
    <td>${esc(fmtDate(claim?.incident?.date ?? claim?.incident_date))}</td>
    <td class="num">${esc(fmtEur(claim?.estimated_amount_eur ?? claim?.incident?.estimated_amount_eur))}</td>
    <td>${statusChip(decision)}</td>
    <td>${decision?.fraud_score == null ? "—" : riskBar(decision.fraud_score)}</td>
    <td class="num">${esc(fmtEur(decision?.eligible_amount_eur))}</td>
  </tr>`;
}

export async function render(root, ctx) {
  root.innerHTML = `<div class="page page-claims">
    <header class="page-header">
      <div><h1 class="page-title">Dossiers</h1><p class="page-sub"></p></div>
      <a class="btn btn-primary" href="#/new">${icon("plus")} Nouveau dossier</a>
    </header>
    <div data-claims-content>${loadingState("Chargement des dossiers…")}</div>
  </div>`;

  const page = root.firstElementChild;
  const content = page.querySelector("[data-claims-content]");
  let records;
  try {
    records = await store.all();
  } catch (err) {
    content.innerHTML = errorState(err);
    content.querySelector('[data-action="retry"]').addEventListener("click", () => ctx.navigate("/claims"));
    return;
  }

  const count = records.length;
  page.querySelector(".page-sub").textContent = count
    ? `${count} dossier${count > 1 ? "s analysés" : " analysé"} · Ouvrez un dossier pour voir sa décision et ses preuves.`
    : "Retrouvez ici les dossiers analysés et leurs décisions.";

  if (!count) {
    content.innerHTML = `<section class="card">${emptyState({
      title: "Aucun dossier analysé",
      text: "Les dossiers déposés apparaîtront ici après analyse.",
    })}</section>`;
    return;
  }

  content.innerHTML = `<div class="claims-tools">
    <div class="seg" role="group" aria-label="Filtrer par statut">
      ${filters.map(([key, label]) => {
        const total = key === "all" ? count : records.filter((r) => filterKey(r.data?.result?.decision) === key).length;
        return `<button type="button" data-filter="${esc(key)}" aria-pressed="${key === "all"}">
          ${esc(label)} <span class="claims-count">${esc(total)}</span>
        </button>`;
      }).join("")}
    </div>
    <label class="claims-search">
      <span class="sr-only">Rechercher par numéro ou titre</span>
      ${icon("search")}
      <input class="input" type="search" placeholder="Rechercher un dossier">
    </label>
  </div>
  <p class="sr-only" role="status" data-claims-count></p>
  <div class="card claims-list" data-claims-list></div>`;

  let active = "all";
  const input = content.querySelector("input");
  const list = content.querySelector("[data-claims-list]");
  const announcement = content.querySelector("[data-claims-count]");
  input.value = ctx.query?.get("q") || "";
  function showRows() {
    const query = searchable(input.value.trim());
    const visible = records.filter((record) =>
      (active === "all" || filterKey(record.data?.result?.decision) === active)
      && [record.claim_id, record.meta?.short_title].some((value) => searchable(value).includes(query))
    );

    announcement.textContent = `${visible.length} dossier${visible.length > 1 ? "s affichés" : " affiché"}`;
    list.innerHTML = visible.length
      ? `<div class="claims-scroll" role="region" aria-label="Liste des dossiers" tabindex="0">
          <table class="table">
            <thead><tr>
              <th scope="col">Dossier</th><th scope="col">Date de l’incident</th>
              <th scope="col" class="num">Montant déclaré</th><th scope="col">Statut</th>
              <th scope="col">Risque</th><th scope="col" class="num">Montant retenu</th>
            </tr></thead>
            <tbody>${visible.map(claimRow).join("")}</tbody>
          </table>
        </div>`
      : emptyState({ title: "Aucun dossier trouvé", text: "Modifiez la recherche ou choisissez un autre statut." });
  }

  content.querySelector(".seg").addEventListener("click", (event) => {
    const button = event.target.closest("[data-filter]");
    if (!button || button.dataset.filter === active) return;
    active = button.dataset.filter;
    content.querySelectorAll("[data-filter]").forEach((item) => {
      item.setAttribute("aria-pressed", String(item === button));
    });
    showRows();
  });
  input.addEventListener("input", showRows);
  list.addEventListener("click", (event) => {
    if (event.target.closest("a") || window.getSelection()?.toString()) return;
    const link = event.target.closest("tr.is-link")?.querySelector("a");
    if (link) ctx.navigate(link.getAttribute("href"));
  });
  showRows();
}
