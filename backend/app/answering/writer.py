"""LLM writer generating short placeholder-only prose (Decision D2: no digits)."""

from __future__ import annotations

import json
import logging

from sqlalchemy.orm import Session

from app.answering.llm import GroqLLMClient, LLMUnavailableError
from app.answering.render import FactRef, render_placeholders
from app.answering.verifier import VerificationReport, verify_draft

logger = logging.getLogger("centsure")

WRITER_SYSTEM_PROMPT = """You write one or two short, neutral, factual sentences explaining
a computed financial summary.
STRICT RULES:
1. NEVER write any digit (0-9), spelled-out number word, amount, rupee, lakh, crore, percent,
   date, month name, or law section number directly.
2. Refer to every value, date, or section ONLY using the exact {{id}} placeholder from facts.
3. Cite sources using [marker] from allowed_citations.
4. NEVER give investment advice or use phrases like "you should invest" or "guaranteed".
5. Return ONLY the prose sentences, nothing else.
"""


def write_and_verify_explanation(
    *,
    intent: str,
    facts: dict[str, FactRef],
    citation_ids: set[str],
    template_explanation: str,
    llm_client: GroqLLMClient | None,
    db: Session | None = None,
    cited_chunk_texts: list[str] | None = None,
    allowed_source_ids: set[str] | None = None,
    used_source_ids: set[str] | None = None,
    current_status: str = "VERIFIED",
    primary_delta_paise: int | None = None,
    has_open_conflict: bool = False,
    uses_unreviewed_or_stated: bool = False,
) -> tuple[str, VerificationReport, bool, int]:
    """Return (rendered_explanation, report, degraded, tokens_used).

    Retries the writer once on verifier failure; falls back to template_explanation
    so an unverified draft is NEVER returned to the user (Decision D8).
    """
    base_report = verify_draft(
        "",
        facts=facts,
        citation_ids=citation_ids,
        cited_chunk_texts=cited_chunk_texts,
        allowed_source_ids=allowed_source_ids,
        used_source_ids=used_source_ids,
        current_status=current_status,
        primary_delta_paise=primary_delta_paise,
        has_open_conflict=has_open_conflict,
        uses_unreviewed_or_stated=uses_unreviewed_or_stated,
    )
    if llm_client is None or not llm_client.enabled:
        return template_explanation, base_report, False, 0

    # Notice: NO numeric values or formatted strings are ever sent to the writer!
    symbolic_facts = [
        {"id": ref.id, "label": ref.label, "kind": ref.kind}
        for ref in facts.values()
        if ref.in_scope
    ]
    user_payload = json.dumps(
        {
            "intent": intent,
            "status": base_report.adjusted_status,
            "facts": symbolic_facts,
            "allowed_citations": sorted(citation_ids),
        }
    )

    tokens = 0
    for attempt in range(2):
        prompt = user_payload
        if attempt == 1:
            prompt += "\nPrevious draft failed verification. Output placeholders only, no digits."
        try:
            resp = llm_client.complete(
                system_prompt=WRITER_SYSTEM_PROMPT,
                user_prompt=prompt,
                db=db,
                temperature=0.0,
                max_tokens=180,
                json_mode=False,
            )
            tokens += resp.tokens
            draft = resp.content.strip()
        except LLMUnavailableError:
            return template_explanation, base_report, True, tokens

        report = verify_draft(
            draft,
            facts=facts,
            citation_ids=citation_ids,
            cited_chunk_texts=cited_chunk_texts,
            allowed_source_ids=allowed_source_ids,
            used_source_ids=used_source_ids,
            current_status=current_status,
            primary_delta_paise=primary_delta_paise,
            has_open_conflict=has_open_conflict,
            uses_unreviewed_or_stated=uses_unreviewed_or_stated,
        )
        if report.passed:
            return render_placeholders(draft, facts), report, False, tokens
        logger.warning(
            json.dumps(
                {
                    "event": "writer_verification_failed",
                    "attempt": attempt + 1,
                    "failed_checks": report.failed_ids(),
                }
            )
        )

    # Failed twice -> discard draft and return deterministic template answer.
    return template_explanation, base_report, True, tokens
