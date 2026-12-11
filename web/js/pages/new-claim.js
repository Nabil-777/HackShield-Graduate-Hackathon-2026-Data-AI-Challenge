// #/new — drop the documents, check the pre-filled form, launch the analysis.
// Mockup: design/redesign/mockups/NewClaim.dc.html. Logic ported from web/legacy/app.js (upload form, PRESETS, autofill).
import { api } from "../core/api.js";
import { esc, icon, fmtEur, toast, ILLU } from "../core/ui.js";
import { setPending } from "./_pending.js";

const ACCEPT = ".png,.jpg,.jpeg,.webp,.svg,.pdf,.txt,.md,.wav,.mp3";
const EXT = {
  image: ["png", "jpg", "jpeg", "webp", "svg"],
  document: ["pdf", "txt", "md"],
  audio: ["wav", "mp3"],
};
const KIND_ICON = { image: "photo", document: "document", audio: "sparkline" };
const KIND_LABEL = { image: "Photo", document: "Devis / document", audio: "Enregistrement audio" };

const POLICIES = [
  ["POL-SYN-AUTO-001", "POL-SYN-AUTO-001 · Premium, franchise 300 €"],
  ["POL-SYN-AUTO-002", "POL-SYN-AUTO-002 · Premium, franchise 500 €"],
  ["POL-SYN-AUTO-003", "POL-SYN-AUTO-003 · Standard, franchise 750 €"],
  ["POL-SYN-AUTO-004", "POL-SYN-AUTO-004 · Basic, responsabilité civile seule"],
  ["POL-UNKNOWN-999", "POL-UNKNOWN-999 · Contrat inconnu (test)"],
];
const TYPES = [
  ["collision", "Collision / accident"],
  ["mechanical_failure", "Panne mécanique (sans collision)"],
  ["glass", "Bris de glace"],
  ["theft", "Vol"],
];

// Ready-made demo claims built from the real sample files in data/sample-claim (served by /api/attachment).
// Fields not listed here come from the automatic reading of the estimate.
const DESC_LEFT = "Choc latéral gauche sur la portière avant gauche lors d'une manœuvre de stationnement.";
const PRESETS = [
  {
    id: "normal", label: "Cas normal",
    note: "Photo du côté gauche + devis de 1 850 € : tout est cohérent.",
    files: ["damage-left-side.svg", "repair-estimate.txt"],
    fields: { claim_id: "CLM-DEMO-NORMAL", policy_id: "POL-SYN-AUTO-001", description: DESC_LEFT },
  },
  {
    id: "mismatch", label: "Montant incohérent",
    note: "Mêmes pièces, mais 9 800 € déclarés alors que le devis indique 1 850 €.",
    files: ["damage-left-side.svg", "repair-estimate.txt"],
    fields: { claim_id: "CLM-DEMO-ECART", policy_id: "POL-SYN-AUTO-001", description: DESC_LEFT, estimated_amount_eur: "9800" },
  },
  {
    id: "missing", label: "Pièce manquante",
    note: "Photo de l'avant seule, sans devis du garage.",
    files: ["damage-front-bumper.svg"],
    fields: {
      claim_id: "CLM-DEMO-MANQUE", policy_id: "POL-SYN-AUTO-001", incident_date: "2026-11-17", incident_type: "collision",
      estimated_amount_eur: "4200", description: "Choc à l'avant sur le pare-chocs, devis pas encore reçu.",
    },
  },
  {
    id: "unknown_policy", label: "Contrat inconnu",
    note: "Pièces correctes, mais le numéro de contrat n'existe pas.",
    files: ["damage-left-side.svg", "repair-estimate.txt"],
    fields: { claim_id: "CLM-DEMO-CONTRAT", policy_id: "POL-UNKNOWN-999", description: DESC_LEFT },
  },
  {
    id: "mechanical", label: "Panne mécanique",
    note: "Panne moteur sans collision, sur un contrat responsabilité civile seule.",
    files: [],
    fields: {
      claim_id: "CLM-DEMO-PANNE", policy_id: "POL-SYN-AUTO-004", incident_date: "2026-11-17", incident_type: "mechanical_failure",
      estimated_amount_eur: "3200", description: "Panne moteur soudaine sur autoroute, sans aucune collision.",
    },
  },
];

const AUTO_FIELDS = ["incident_date", "incident_type", "estimated_amount_eur", "description"];

function kindOf(name) {
  const ext = String(name).split(".").pop().toLowerCase();
  return Object.keys(EXT).find((k) => EXT[k].includes(ext)) || null;
}

function fmtSize(bytes) {
  if (bytes < 1024) return `${bytes} o`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} Ko`;
  return `${(bytes / 1024 / 1024).toFixed(1).replace(".", ",")} Mo`;
}

function defaultClaimId() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `CLM-DEPOT-${pad(d.getMonth() + 1)}${pad(d.getDate())}-${pad(d.getHours())}${pad(d.getMinutes())}`;
}

function field(name, label, control, hint = "") {
  return `<div class="field" data-field="${name}">
    <label class="field-label" for="nc-${name}">${esc(label)}<span class="source-badge" data-badge="${name}" hidden></span></label>
    ${control}
    ${hint ? `<span class="hint" id="nc-${name}-hint">${esc(hint)}</span>` : ""}
    <span class="nc-error" id="nc-${name}-err" role="alert" hidden></span>
  </div>`;
}

export async function render(root, ctx) {
  root.innerHTML = `<div class="page page-new-claim">
    <header class="nc-header">
      <div>
        <h1 class="page-title">Nouveau dossier</h1>
        <p class="page-sub">Déposez les pièces : les champs se remplissent seuls, vous vérifiez, puis l'analyse prend quelques secondes.</p>
      </div>
      <ol class="nc-steps" aria-label="Étapes" data-el="steps">
        <li data-step="1"><span class="nc-step-dot"></span>Pièces</li>
        <li class="nc-step-line" aria-hidden="true"></li>
        <li data-step="2"><span class="nc-step-dot"></span>Vérifier</li>
        <li class="nc-step-line" aria-hidden="true"></li>
        <li data-step="3"><span class="nc-step-dot"></span>Analyser</li>
      </ol>
    </header>

    <section class="nc-presets" aria-labelledby="nc-presets-title">
      <div class="nc-presets-row">
        <h2 class="nc-presets-title" id="nc-presets-title">Démonstration rapide</h2>
        <span class="nc-presets-lead">Chargez un exemple prêt à l'emploi :</span>
        <div class="nc-chips" role="group" aria-labelledby="nc-presets-title">
          ${PRESETS.map((p) => `<button type="button" class="nc-chip" data-preset="${p.id}" aria-pressed="false">${esc(p.label)}</button>`).join("")}
        </div>
      </div>
      <p class="nc-presets-note" data-el="preset-note" aria-live="polite" hidden></p>
    </section>

    <form class="nc-form" novalidate data-el="form">
      <div class="nc-cols">
        <section class="nc-left" aria-labelledby="nc-files-title">
          <h2 class="sr-only" id="nc-files-title">Pièces du dossier</h2>
          <div class="nc-drop" tabindex="0" role="button" aria-describedby="nc-drop-hint" data-el="drop">
            <img src="${ILLU("empty-upload")}" alt="" />
            <span class="nc-drop-title">Glissez vos pièces ici</span>
            <span class="nc-drop-hint" id="nc-drop-hint">Photos (JPG, PNG, WebP, SVG) · devis PDF, même scanné, ou TXT · audio WAV ou MP3</span>
            <span class="btn btn-secondary btn-sm nc-drop-btn" aria-hidden="true">${icon("upload")}Parcourir les fichiers</span>
          </div>
          <input type="file" multiple accept="${ACCEPT}" hidden data-el="input" />
          <p class="nc-error" data-el="file-error" role="alert" hidden></p>
          <ul class="card nc-files" role="list" aria-label="Pièces ajoutées" data-el="files" hidden></ul>
          <div class="nc-memory" data-el="memory" hidden></div>
        </section>

        <section class="card nc-card" aria-labelledby="nc-form-title">
          <div class="nc-card-head">
            <h2 class="card-title" id="nc-form-title">Déclaration du sinistre</h2>
            <span class="nc-autostatus" data-el="autostatus" aria-live="polite">Remplissez les champs ou déposez un devis.</span>
          </div>
          <div class="nc-grid">
            ${field("claim_id", "Numéro de dossier", `<input class="input mono" id="nc-claim_id" name="claim_id" type="text" required autocomplete="off" value="${esc(defaultClaimId())}" aria-describedby="nc-claim_id-err" />`)}
            ${field("policy_id", "Contrat", `<select class="select" id="nc-policy_id" name="policy_id">${POLICIES.map(([v, l]) => `<option value="${v}">${esc(l)}</option>`).join("")}</select>`)}
            ${field("incident_date", "Date du sinistre", `<input class="input" id="nc-incident_date" name="incident_date" type="date" required aria-describedby="nc-incident_date-err" />`)}
            ${field("incident_type", "Type d'événement", `<select class="select" id="nc-incident_type" name="incident_type">${TYPES.map(([v, l]) => `<option value="${v}">${esc(l)}</option>`).join("")}</select>`)}
            ${field("estimated_amount_eur", "Montant déclaré (€)", `<input class="input" id="nc-estimated_amount_eur" name="estimated_amount_eur" type="number" min="0" step="any" inputmode="decimal" required aria-describedby="nc-estimated_amount_eur-err" />`)}
          </div>
          ${field("description", "Description de l'accident", `<textarea class="textarea" id="nc-description" name="description" rows="3" required aria-describedby="nc-description-hint nc-description-err"></textarea>`, "Français ou anglais. Elle est comparée aux photos et au devis.")}
          <div class="nc-tip">${icon("info", "icon icon-sm")}<span>Vous pouvez modifier un champ pour tester le système : par exemple, déclarer 9 800 € alors que le devis dit 1 850 €.</span></div>
        </section>
      </div>

      <div class="nc-footer">
        <span class="nc-summary" data-el="summary" aria-live="polite">Aucune pièce jointe</span>
        <a class="btn btn-ghost" href="#/home">Annuler</a>
        <button type="submit" class="btn btn-primary" data-el="submit">Lancer l'analyse ${icon("chevron-right")}</button>
      </div>
    </form>
  </div>`;

  const page = root.querySelector(".page-new-claim");
  const $ = (name) => page.querySelector(`[data-el="${name}"]`);
  const form = $("form");
  const el = (name) => form.elements[name];

  let alive = true;
  let files = [];               // [{id, file, kind, note, tone}]
  let nextId = 1;
  let extractToken = 0;
  let presetToken = 0;
  let extracting = false;
  let extractPromise = null;
  let presetPromise = null;     // pending preset download (submit waits for it)
  const touched = new Set();    // fields the user edited by hand (never overwritten by autofill)

  // ---------- Steps ----------
  function updateSteps(current) {
    page.querySelectorAll("[data-step]").forEach((li) => {
      const n = Number(li.dataset.step);
      li.classList.toggle("is-done", n < current);
      li.classList.toggle("is-current", n === current);
      if (n === current) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
      li.querySelector(".nc-step-dot").innerHTML = n < current ? icon("check-circle", "icon icon-sm") : String(n);
    });
  }
  const hasContent = () => files.length > 0 || touched.size > 0 || page.querySelector(".nc-chip[aria-pressed='true']");
  const refreshStep = () => updateSteps(hasContent() ? 2 : 1);

  // ---------- Auto-fill badges ----------
  function setBadge(name, text) {
    const b = form.querySelector(`[data-badge="${name}"]`);
    const wrap = form.querySelector(`[data-field="${name}"]`);
    if (!b) return;
    b.textContent = text || "";
    b.hidden = !text;
    wrap?.classList.toggle("is-auto", Boolean(text));
  }
  function setField(name, value, badge = null) {
    const input = el(name);
    if (!input || value == null) return;
    input.value = String(value);
    setBadge(name, badge);
    clearError(name);
  }

  // ---------- Validation ----------
  function showError(name, msg) {
    const err = form.querySelector(`#nc-${name}-err`);
    const input = el(name);
    if (err) { err.textContent = msg; err.hidden = false; }
    input?.setAttribute("aria-invalid", "true");
  }
  function clearError(name) {
    const err = form.querySelector(`#nc-${name}-err`);
    if (err) { err.textContent = ""; err.hidden = true; }
    el(name)?.removeAttribute("aria-invalid");
  }
  function validate() {
    const errors = [];
    const id = el("claim_id").value.trim();
    if (!id) errors.push(["claim_id", "Indiquez un numéro de dossier."]);
    else if (!/^[A-Za-z0-9._-]{3,40}$/.test(id)) errors.push(["claim_id", "Lettres, chiffres, tirets uniquement (3 à 40 caractères)."]);
    const date = el("incident_date").value;
    if (!date) errors.push(["incident_date", "Indiquez la date du sinistre."]);
    else if (date > new Date().toISOString().slice(0, 10)) errors.push(["incident_date", "La date du sinistre ne peut pas être dans le futur."]);
    const amt = el("estimated_amount_eur").value;
    if (amt === "") errors.push(["estimated_amount_eur", "Indiquez le montant déclaré."]);
    else if (!(Number(amt) >= 0)) errors.push(["estimated_amount_eur", "Le montant doit être un nombre positif."]);
    const desc = el("description").value.trim();
    if (desc.length < 10) errors.push(["description", "Décrivez l'accident en une phrase (10 caractères minimum)."]);
    ["claim_id", "incident_date", "estimated_amount_eur", "description"].forEach(clearError);
    errors.forEach(([n, m]) => showError(n, m));
    return errors;
  }

  // User edits: badge disappears, field is no longer overwritten by autofill.
  form.addEventListener("input", (ev) => {
    const name = ev.target.name;
    if (!name) return;
    touched.add(name);
    setBadge(name, null);
    clearError(name);
    refreshStep();
  });
  form.addEventListener("change", (ev) => {
    const name = ev.target.name;
    if (name && ev.target.tagName === "SELECT") { touched.add(name); setBadge(name, null); }
  });

  // ---------- Files ----------
  function renderFiles() {
    const list = $("files");
    list.hidden = files.length === 0;
    list.innerHTML = files.map((f) => `<li class="nc-file">
      <span class="nc-file-icon ${f.tone === "warn" ? "is-warn" : ""}">${icon(f.tone === "warn" ? "alert-triangle" : KIND_ICON[f.kind])}</span>
      <span class="nc-file-main">
        <span class="nc-file-name">${esc(f.file.name)}</span>
        <span class="nc-file-note ${f.tone ? `is-${f.tone}` : ""}">${esc(KIND_LABEL[f.kind])} · ${esc(fmtSize(f.file.size))}${f.note ? ` · ${esc(f.note)}` : ""}</span>
      </span>
      <button type="button" class="nc-file-remove" data-remove="${f.id}" aria-label="Retirer ${esc(f.file.name)}">${icon("x")}</button>
    </li>`).join("");
    const n = files.length;
    const byKind = (k) => files.filter((f) => f.kind === k).length;
    $("summary").textContent = n
      ? `${n} pièce${n > 1 ? "s" : ""} · ${[["image", "photo"], ["document", "document"], ["audio", "audio"]]
        .filter(([k]) => byKind(k)).map(([k, w]) => `${byKind(k)} ${w}${byKind(k) > 1 && w !== "audio" ? "s" : ""}`).join(", ")}`
      : "Aucune pièce jointe";
    refreshStep();
  }

  function addFiles(list, { replace = false } = {}) {
    const rejected = [];
    let added = 0;
    if (replace) files = [];
    for (const file of list) {
      const kind = kindOf(file.name);
      if (!kind) { rejected.push(file.name); continue; }
      if (files.some((f) => f.file.name === file.name && f.file.size === file.size)) continue;
      files.push({ id: nextId++, file, kind, note: kind === "document" ? "lecture…" : "", tone: "" });
      added++;
    }
    const errEl = $("file-error");
    if (rejected.length) {
      errEl.textContent = `Format non accepté : ${rejected.join(", ")}. Utilisez une photo, un devis PDF/TXT ou un audio WAV/MP3.`;
      errEl.hidden = false;
    } else errEl.hidden = true;
    renderFiles();
    return added;
  }

  page.addEventListener("click", (ev) => {
    const rm = ev.target.closest("[data-remove]");
    if (!rm) return;
    const id = Number(rm.dataset.remove);
    const idx = files.findIndex((f) => f.id === id);
    if (idx < 0) return;
    const name = files[idx].file.name;
    files.splice(idx, 1);
    renderFiles();
    toast(`${name} retiré`);
    runExtract();
    // keep focus in the list (or on the dropzone when it's empty)
    (page.querySelector("[data-remove]") || $("drop")).focus();
  });

  const drop = $("drop");
  const input = $("input");
  drop.addEventListener("click", () => input.click());
  drop.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); input.click(); }
  });
  input.addEventListener("change", () => {
    if (!input.files?.length) return;
    const picked = [...input.files];
    input.value = "";
    if (addFiles(picked)) { clearPreset(); runExtract(); }
  });
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (ev) => { ev.preventDefault(); drop.classList.add("is-over"); }));
  ["dragleave", "dragend"].forEach((t) => drop.addEventListener(t, () => drop.classList.remove("is-over")));
  drop.addEventListener("drop", (ev) => {
    ev.preventDefault();
    drop.classList.remove("is-over");
    const dropped = [...(ev.dataTransfer?.files || [])];
    if (!dropped.length) return;
    if (addFiles(dropped)) { clearPreset(); runExtract(); }
  });

  // ---------- Auto-extraction from the estimate ----------
  function runExtract() {
    extractPromise = doExtract();
    return extractPromise;
  }
  async function doExtract() {
    const token = ++extractToken;
    const docs = files.filter((f) => f.kind === "document");
    const status = $("autostatus");
    if (!docs.length) {
      extracting = false;
      status.textContent = files.length
        ? "Pas de devis joint : remplissez les champs vous-même."
        : "Remplissez les champs ou déposez un devis.";
      return null;
    }
    extracting = true;
    status.innerHTML = `<span class="spinner nc-mini-spin" aria-hidden="true"></span>Lecture du devis…`;
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f.file));
    try {
      const ext = await api.extractPreview(fd);
      if (!alive || token !== extractToken) return null;
      const ocr = ext.extraction_method === "rapidocr";
      const tag = ocr ? "Auto · Devis scanné" : "Auto · Devis";
      const filled = [];
      if (ext.estimated_amount_eur != null && !touched.has("estimated_amount_eur")) {
        setField("estimated_amount_eur", ext.estimated_amount_eur, tag); filled.push("montant");
      }
      if (ext.suggested_incident_date && !touched.has("incident_date")) {
        setField("incident_date", ext.suggested_incident_date, "Auto · Devis − 1 jour"); filled.push("date");
      }
      if (ext.incident_type && ext.extracted && !touched.has("incident_type")) {
        setField("incident_type", ext.incident_type, "Auto · Devis");
      }
      if (ext.description && !touched.has("description")) {
        setField("description", ext.description, "Auto · Devis"); filled.push("zone");
      }
      // per-file notes
      for (const f of docs) {
        if (f.file.name === ext.source_file && ext.extracted) {
          const found = [];
          if (ext.estimated_amount_eur != null) found.push(fmtEur(ext.estimated_amount_eur));
          if (ext.estimate_date) found.push("date");
          if (ext.zones?.length) found.push("zone");
          f.note = `${ocr ? "scan lu (OCR)" : "texte lu"}${found.length ? ` : ${found.join(", ")} trouvés` : ""}`;
          f.tone = "ok";
        } else if (f.file.name === ext.source_file) {
          f.note = "rien de lisible trouvé"; f.tone = "warn";
        } else {
          f.note = "document joint"; f.tone = "";
        }
      }
      renderFiles();
      status.textContent = ext.extracted
        ? `Pré-rempli depuis ${ext.source_file || "le devis"} : modifiable`
        : "Devis illisible : remplissez les champs vous-même.";
      return ext;
    } catch (err) {
      if (!alive || token !== extractToken) return null;
      docs.forEach((f) => { f.note = "lecture automatique indisponible"; f.tone = "warn"; });
      renderFiles();
      status.textContent = "Lecture automatique indisponible : saisie manuelle.";
      return null;
    } finally {
      if (token === extractToken) extracting = false;
    }
  }

  // ---------- Presets ----------
  function clearPreset() {
    presetToken++;
    page.querySelectorAll(".nc-chip").forEach((c) => { c.setAttribute("aria-pressed", "false"); c.removeAttribute("aria-busy"); });
    $("preset-note").hidden = true;
  }

  async function loadPreset(p, chipEl) {
    const token = ++presetToken;
    page.querySelectorAll(".nc-chip").forEach((c) => c.setAttribute("aria-pressed", String(c === chipEl)));
    chipEl.setAttribute("aria-busy", "true");
    const note = $("preset-note");
    note.textContent = `${p.note} Chargement des pièces…`;
    note.hidden = false;
    try {
      const fetched = await Promise.all(p.files.map(async (name) => {
        const resp = await fetch(`/api/attachment?rel=${encodeURIComponent(`sample-claim/${name}`)}`);
        if (!resp.ok) throw new Error(`Pièce d'exemple introuvable : ${name}`);
        const blob = await resp.blob();
        return new File([blob], name, { type: blob.type || "application/octet-stream" });
      }));
      if (!alive || token !== presetToken) return;
      touched.clear();
      AUTO_FIELDS.forEach((n) => setBadge(n, null));
      addFiles(fetched, { replace: true });
      await runExtract();
      if (!alive || token !== presetToken) return;
      for (const [name, value] of Object.entries(p.fields)) setField(name, value, null);
      validate();
      note.textContent = `${p.note} Vérifiez puis lancez l'analyse.`;
      refreshStep();
    } catch (err) {
      if (!alive || token !== presetToken) return;
      note.textContent = `Exemple indisponible : ${err.message}`;
      chipEl.setAttribute("aria-pressed", "false");
    } finally {
      chipEl.removeAttribute("aria-busy");
    }
  }

  page.querySelectorAll(".nc-chip").forEach((chipEl) => {
    chipEl.addEventListener("click", () => {
      const p = PRESETS.find((x) => x.id === chipEl.dataset.preset);
      if (!p) return;
      const run = loadPreset(p, chipEl);
      presetPromise = run;
      run.finally(() => { if (presetPromise === run) presetPromise = null; });
    });
  });

  // ---------- Session memory (duplicate photo / estimate detection) ----------
  function renderMemory(mem) {
    const box = $("memory");
    if (!mem) { box.hidden = true; return; }
    const p = Number(mem.remembered_photos || 0);
    const d = Number(mem.remembered_documents || 0);
    box.innerHTML = `<span class="nc-memory-text" title="Sert à repérer une même photo ou un même devis réutilisé entre dossiers.">
        ${icon("lock", "icon icon-sm")}Mémoire de session : ${p} photo${p > 1 ? "s" : ""} / ${d} devis</span>
      <button type="button" class="btn btn-ghost btn-sm" data-el="mem-reset" ${p + d === 0 ? "disabled" : ""}>Réinitialiser</button>`;
    box.hidden = false;
    box.querySelector('[data-el="mem-reset"]').addEventListener("click", async (ev) => {
      ev.currentTarget.disabled = true;
      try {
        const out = await api.resetSessionMemory();
        if (!alive) return;
        renderMemory(out);
        toast("Mémoire de session réinitialisée");
      } catch (err) {
        toast(`Réinitialisation impossible : ${err.message}`);
        if (alive) renderMemory(mem);
      }
    });
  }
  api.sessionStatus().then((m) => { if (alive) renderMemory(m); }).catch(() => {});

  // ---------- Submit ----------
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const submitBtn = $("submit");
    if (submitBtn.disabled) return;
    if (presetPromise || (extracting && extractPromise)) {
      // Let the example download / estimate reading finish so the values sent are the ones shown.
      submitBtn.disabled = true;
      try {
        await presetPromise;
        if (extracting) await extractPromise;
      } catch (_) { /* errors are shown by the preset / extraction code */ } finally { submitBtn.disabled = false; }
      if (!alive) return;
    }
    const errors = validate();
    if (errors.length) {
      el(errors[0][0])?.focus();
      return;
    }
    const fd = new FormData();
    const claimId = el("claim_id").value.trim();
    fd.append("claim_id", claimId);
    fd.append("policy_id", el("policy_id").value);
    fd.append("incident_date", el("incident_date").value);
    fd.append("incident_type", el("incident_type").value);
    fd.append("estimated_amount_eur", String(Number(el("estimated_amount_eur").value)));
    fd.append("description", el("description").value.trim());
    files.forEach((f) => fd.append("files", f.file));
    setPending({
      formData: fd,
      claimId,
      files: files.map((f) => ({ name: f.file.name, kind: f.kind })),
      hasAudio: files.some((f) => f.kind === "audio"),
    });
    updateSteps(3);
    ctx.navigate("/analysis/upload");
  });

  updateSteps(1);

  return () => {
    alive = false;
    extractToken++;
    presetToken++;
  };
}
