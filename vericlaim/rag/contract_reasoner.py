"""Section-aware Hybrid Contract Reasoner (BM25 + Bilingual Subword TF-IDF / Dense MiniLM + RRF)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from vericlaim.ontology import normalize_text
from vericlaim.schemas import EvidenceItem, EvidenceStore

_CLAUSE_HEADER_RE = re.compile(r"^##\s+Clause\s+(C-[0-9A-Z-]+)\s*[-–:]\s*(.+)$", re.MULTILINE)


@dataclass(frozen=True)
class ContractClause:
    clause_id: str
    title: str
    body: str
    source_file: str

    @property
    def full_text(self) -> str:
        return f"{self.clause_id} {self.title}. {self.body}"

    @property
    def evidence_id(self) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", self.clause_id.lower()).strip("-")
        return f"ev-contract-{slug}"


def parse_contract_markdown(contract_path: Path) -> list[ContractClause]:
    """Chunk a Markdown insurance policy by explicit ## Clause C-xx headers."""
    text = contract_path.read_text(encoding="utf-8")
    matches = list(_CLAUSE_HEADER_RE.finditer(text))
    clauses: list[ContractClause] = []
    for idx, match in enumerate(matches):
        clause_id = match.group(1).strip()
        title = match.group(2).strip()
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        clauses.append(
            ContractClause(
                clause_id=clause_id,
                title=title,
                body=body,
                source_file=contract_path.name,
            )
        )
    return clauses


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", normalize_text(text))


class HybridClauseRetriever:
    """Hybrid lexical (Okapi BM25) + bilingual character/word n-gram cosine retriever fused by RRF."""

    def __init__(self, clauses: list[ContractClause]) -> None:
        self.clauses = clauses
        corpus_norm = [normalize_text(c.full_text) for c in clauses]
        tokenized = [_tokenize(doc) or ["empty"] for doc in corpus_norm]
        self._bm25 = BM25Okapi(tokenized) if clauses else None
        self._tfidf = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5))
        self._tfidf_matrix = self._tfidf.fit_transform(corpus_norm) if clauses else None

    def retrieve(self, query: str, top_k: int = 5) -> list[tuple[ContractClause, float]]:
        if not self.clauses or self._bm25 is None or self._tfidf_matrix is None:
            return []
        q_norm = normalize_text(query)
        q_tokens = _tokenize(q_norm) or ["claim"]

        bm25_scores = np.asarray(self._bm25.get_scores(q_tokens), dtype=np.float64)
        bm25_ranks = np.argsort(-bm25_scores)

        q_vec = self._tfidf.transform([q_norm])
        sem_scores = cosine_similarity(q_vec, self._tfidf_matrix).ravel()
        sem_ranks = np.argsort(-sem_scores)

        rrf_k = 60.0
        rrf_scores = np.zeros(len(self.clauses), dtype=np.float64)
        for rank_pos, doc_idx in enumerate(bm25_ranks):
            rrf_scores[doc_idx] += 1.0 / (rrf_k + rank_pos + 1)
        for rank_pos, doc_idx in enumerate(sem_ranks):
            rrf_scores[doc_idx] += 1.0 / (rrf_k + rank_pos + 1)

        max_possible = 2.0 / (rrf_k + 1.0)
        order = np.argsort(-rrf_scores)[:top_k]
        return [
            (self.clauses[int(i)], round(min(0.99, float(rrf_scores[int(i)] / max_possible)), 3))
            for i in order
        ]


def _build_query_from_store(store: EvidenceStore) -> str:
    """Construct a bilingual search query strictly from EvidenceStore entries (no raw file access)."""
    terms: list[str] = []
    for ev in store.evidences:
        attrs = ev.attributes
        if ev.evidence_id == "ev-form-incident-type":
            ev_type = str(attrs.get("event_type", ""))
            terms.append(ev_type.replace("_", " "))
            if ev_type == "collision":
                terms.append("collision damage covered effective dates consistent deductible")
            elif ev_type == "mechanical_failure":
                terms.append("mechanical failure engine without collision excluded")
        if ev.evidence_id == "ev-form-missing-attachments" or attrs.get("usable") is False:
            terms.append("missing evidence reasonable evidence human review")
        if ev.evidence_id == "ev-policy-coverage" and float(attrs.get("deductible_eur", 0)) > 0:
            terms.append("deductible subtracted eligible repair amount")
    terms.append("contradictions date damage description repair estimate fraud review")
    return " ".join(terms)


def run_contract_reasoner(
    store: EvidenceStore,
    clauses: list[ContractClause],
    top_k: int = 5,
) -> list[EvidenceItem]:
    """Retrieve relevant contract clauses using ONLY EvidenceStore and emit schema-valid ev-contract-* items."""
    retriever = HybridClauseRetriever(clauses)
    query = _build_query_from_store(store)
    ranked = retriever.retrieve(query, top_k=min(top_k, len(clauses)))

    clause_evidences: list[EvidenceItem] = []
    for clause, score in ranked:
        clause_evidences.append(
            EvidenceItem(
                evidence_id=clause.evidence_id,
                source_type="contract",
                source_ref=f"{clause.source_file}#{clause.clause_id}",
                claim=f"Clause {clause.clause_id} ({clause.title}) : {clause.body}",
                confidence=max(0.75, score),
                attributes={
                    "clause_id": clause.clause_id,
                    "title": clause.title,
                    "retrieval_score": score,
                },
            )
        )
    return clause_evidences
