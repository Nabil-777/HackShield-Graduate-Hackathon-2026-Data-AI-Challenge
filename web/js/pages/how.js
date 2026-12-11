import { SPOT, chip, esc, icon } from "../core/ui.js";

const JURY_FAQ = [
  {
    q: "Quelle partie est déterministe et quelle partie est probabiliste ?",
    a: "Déterministes : la validation d'entrée (magic bytes, anti-path-traversal), les 6 règles de cohérence inter-modale, l'arbre de priorité de l'arbitre aveugle, le calcul de la franchise et le validateur de citations à 2 niveaux. Probabilistes : la vision à 2 étages (YOLO26n COCO Gate + YOLO26n-seg VehiDE), l'OCR RapidOCR sur PDF scannés, le classement RAG BM25 + RRF, le scoreur Noisy-OR (ou ML calibré) et le rédacteur LLM optionnel.",
  },
  {
    q: "Comment empêchez-vous l'arbitre d'utiliser une pièce brute ?",
    a: "La fonction arbitrate() ne reçoit que l'objet Pydantic EvidenceStore (aucun chemin de fichier ni répertoire de travail). Un test automatisé supprime physiquement tous les fichiers bruts avant l'arbitrage et vérifie que les décisions sont identiques ; l'application re-vérifie cet invariant en direct après chaque analyse.",
  },
  {
    q: "Comment détectez-vous une citation inventée ?",
    a: "Le validateur impose deux contrôles : (1) chaque identifiant ev-* ou clause citée doit exister dans l'EvidenceStore et le contrat, et (2) les préconditions logiques doivent être satisfaites (ex. covered exige date, type, devis et clause C-01). Toute référence inventée lève citation_invalid, déclenche jusqu'à 2 régénérations puis bascule sur le rédacteur déterministe (50/50 injections bloquées).",
  },
  {
    q: "Quels cas doivent obligatoirement être transmis à un humain ?",
    a: "Clause C-03 (revue humaine) : pièce obligatoire manquante, photo floue ou hors-véhicule, contrat inconnu, panne isolée d'agent (safe_run) ou audio sans moteur ASR (model_unavailable). Clause C-04 (vérification renforcée) : contradiction matérielle (devis antérieur au sinistre, écart de montant, zone incompatible, pHash dupliqué, EXIF antidaté) ou score ≥ 0,55 — jamais de refus automatique pour suspicion de fraude.",
  },
  {
    q: "Qu'avez-vous mesuré, et quelles erreurs restent non mesurées ?",
    a: "Mesuré : VeriClaim-400 (300 dossiers cachés avec IC 95 % bootstrap), suite adversariale OOD-25 (F1 fraude 0,600), 30 devis FR (dont 5 scans RapidOCR), sensibilité 3×3 (0/300 bascules), indisponibilité par agent et vision VehiDE sur 2 322 photos (Box mAP@50 = 0,418). Non mesuré : un jeu terrain réel annoté à l'aveugle par des gestionnaires externes (kit prêt), la localisation de panneaux carrosserie sur photos brutes non taguées, et les fraudes par collusion aux pièces parfaitement cohérentes (les 6 faux négatifs observés).",
  },
];

export async function render(root) {
  root.innerHTML = `
    <div class="page page-how stack">
      <header class="page-header">
        <div>
          <h1 class="page-title">Comment ça marche</h1>
          <p class="page-sub">Deux frontières isolent la lecture des pièces de la décision finale. L'arbitre ne voit jamais un fichier brut : uniquement des preuves numérotées qu'il doit citer.</p>
        </div>
      </header>

      <section class="card card-pad stack" aria-label="Frontière 1 : lecture des pièces">
        <div class="how-boundary-head">
          ${chip("Frontière 1", "info", "eye")}
          <h2 class="card-title">Lire les pièces : 5 agents spécialisés en parallèle</h2>
        </div>

        <div class="how-flow-b1">
          <div class="how-node">
            <strong>Dossier entrant</strong>
            <span>Formulaire, photos, devis PDF, contrat, audio FNOL (contrôle magic bytes)</span>
          </div>

          <div class="how-chevron" aria-hidden="true">${icon("chevron-right", "icon icon-lg")}</div>

          <div class="how-agents-grid" aria-label="Agents spécialistes Frontière 1">
            <div class="how-agent">
              <img src="${SPOT("form-agent")}" alt="" />
              <div class="how-agent-body">
                <strong>form_agent</strong>
                <span>Dates, type de sinistre, zones et montant déclaré</span>
              </div>
            </div>

            <div class="how-agent">
              <img src="${SPOT("image-agent")}" alt="" />
              <div class="how-agent-body">
                <strong>image_agent</strong>
                <span>Stage-1 Vehicle Gate + YOLO26n-seg (VehiDE) + pHash/EXIF</span>
              </div>
            </div>

            <div class="how-agent">
              <img src="${SPOT("document-agent")}" alt="" />
              <div class="how-agent-body">
                <strong>document_agent</strong>
                <span>Devis PDF via PyMuPDF ou RapidOCR (scans)</span>
              </div>
            </div>

            <div class="how-agent">
              <img src="${SPOT("contract-agent")}" alt="" />
              <div class="how-agent-body">
                <strong>policy_loader</strong>
                <span>Garanties actives, période de validité et franchise</span>
              </div>
            </div>

            <div class="how-agent is-wide">
              <span class="how-agent-icon" aria-hidden="true">${icon("info")}</span>
              <div class="how-agent-body">
                <strong>audio_agent (4e modalité FNOL)</strong>
                <span>Inspection WAV + transcript sidecar hors-ligne ; repli transparent model_unavailable si aucun ASR local</span>
              </div>
            </div>
          </div>

          <div class="how-chevron" aria-hidden="true">${icon("chevron-right", "icon icon-lg")}</div>

          <div class="how-node is-strong">
            <strong>EvidenceStore</strong>
            <span>Preuves typées <span class="mono">ev-*</span>, contrat JSON Schema validé par Pydantic v2</span>
          </div>
        </div>
      </section>

      <section class="card card-pad stack" aria-label="Frontière 2 : arbitrage aveugle">
        <div class="how-boundary-head">
          ${chip("Frontière 2", "covered", "lock")}
          <h2 class="card-title">Décider : uniquement à partir de l'EvidenceStore</h2>
        </div>

        <div class="how-flow-b2">
          <div class="how-b2-step">
            <strong>RAG Contrat (BM25 + RRF)</strong>
            <span>Retrouve les clauses contractuelles applicables (C-01 à C-05) avec score de pertinence.</span>
          </div>

          <div class="how-chevron" aria-hidden="true">${icon("chevron-right")}</div>

          <div class="how-b2-step">
            <strong>Auditeur de cohérence</strong>
            <span>Vérifie 6 règles croisées : dates, montants, zones de dommage, pHash et EXIF.</span>
          </div>

          <div class="how-chevron" aria-hidden="true">${icon("chevron-right")}</div>

          <div class="how-b2-step">
            <strong>Score Noisy-OR</strong>
            <span>Combine 8 signaux explicables (<span class="mono">S = 1 − ∏(1 − w·c)</span>), seuil livré 0,55.</span>
          </div>

          <div class="how-chevron" aria-hidden="true">${icon("chevron-right")}</div>

          <div class="how-b2-step is-arbiter">
            <div class="how-b2-step-head">
              <img src="${SPOT("arbiter")}" alt="" />
              <strong>Arbitre aveugle</strong>
            </div>
            <span>Arbre déterministe sans aucun accès disque ni pièce brute.</span>
          </div>

          <div class="how-chevron" aria-hidden="true">${icon("chevron-right")}</div>

          <div class="how-b2-step">
            <strong>Validateur &amp; lettre</strong>
            <span>Vérifie 100 % des citations et préconditions avant d'écrire la lettre client.</span>
          </div>
        </div>

        <div class="grid grid-3" aria-label="Trois issues possibles">
          <div class="how-outcome is-covered">
            <div>${chip("Couvert · paiement auto", "covered", "check-circle")}</div>
            <p>Dossier complet et cohérent : règlement automatique net de franchise (C-01, C-05) ou exclusion claire (C-02), avec lettre prête.</p>
          </div>
          <div class="how-outcome is-human">
            <div>${chip("Revue humaine · C-03", "human", "user-check")}</div>
            <p>Pièce manquante, photo floue, contrat inconnu ou panne d'agent : dossier orienté vers un gestionnaire, jamais traité comme fraude.</p>
          </div>
          <div class="how-outcome is-fraud">
            <div>${chip("Vérification renforcée · C-04", "fraud", "flag")}</div>
            <p>Contradiction matérielle ou score ≥ 0,55 : revue humaine spécialisée obligatoire, jamais de refus automatique.</p>
          </div>
        </div>
      </section>

      <section class="card card-pad stack" aria-label="Questions de soutenance du jury">
        <h2 class="card-title">Questions fréquentes du jury</h2>
        <div class="how-faq">
          ${JURY_FAQ.map(
            (item, idx) => `
            <details${idx === 0 ? " open" : ""}>
              <summary>
                <span>${esc(item.q)}</span>
                ${icon("chevron-down")}
              </summary>
              <p class="how-faq-answer">${esc(item.a)}</p>
            </details>
          `
          ).join("")}
        </div>
      </section>
    </div>
  `;
}
