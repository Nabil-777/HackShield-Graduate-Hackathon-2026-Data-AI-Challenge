"""Optional LiteLLM adapter implementing ExplanationGeneratorPort (strictly blind to raw files)."""

from __future__ import annotations

import json
import os

from dotenv import load_dotenv

from vericlaim.schemas import DecisionOutput, EvidenceStore


class LiteLLMExplainer:
    """Calls LiteLLM when LLM_API_KEY and LLM_MODEL are configured in .env."""

    def __init__(self, model: str | None = None, api_key: str | None = None) -> None:
        load_dotenv()
        self.model = model or os.getenv("LLM_MODEL", "").strip()
        self.api_key = api_key or os.getenv("LLM_API_KEY", "").strip()

    @property
    def is_configured(self) -> bool:
        return bool(self.model and self.api_key)

    def generate_explanation(
        self,
        store: EvidenceStore,
        draft_decision: DecisionOutput,
    ) -> tuple[str, list[str]]:
        if not self.is_configured:
            raise RuntimeError("LiteLLM non configure (LLM_API_KEY / LLM_MODEL vides).")

        import litellm

        allowed_ev_ids = [ev.evidence_id for ev in store.evidences]
        allowed_clauses = [
            str(ev.attributes["clause_id"])
            for ev in store.evidences
            if ev.source_type == "contract" and "clause_id" in ev.attributes
        ]
        prompt = (
            "Tu es l'arbitre aveugle VeriClaim. Tu ne dois utiliser QUE l'EvidenceStore suivant.\n"
            f"Decision deterministe : decision={draft_decision.decision}, route={draft_decision.route}, "
            f"eligible_amount_eur={draft_decision.eligible_amount_eur}.\n"
            f"Identifiants autorises : {allowed_ev_ids + allowed_clauses}.\n"
            "Ne formule jamais d'accusation de fraude. Reponds uniquement en JSON strict : "
            '{"explanation": "...", "citations": ["..."]}\n\n'
            f"EvidenceStore:\n{json.dumps(store.to_schema_dict(), ensure_ascii=False)}"
        )
        resp = litellm.completion(
            model=self.model,
            api_key=self.api_key,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            timeout=15,
        )
        content = resp.choices[0].message.content.strip()
        if content.startswith("```"):
            content = content.strip("`").removeprefix("json").strip()
        parsed = json.loads(content)
        return str(parsed["explanation"]), [str(c) for c in parsed["citations"]]
