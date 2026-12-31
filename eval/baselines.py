"""Published B0 (full-context) and B1 (vector-only RAG) baseline runners.

Both baselines receive fair, honest prompts instructing them to cite sources and say
when information is missing. Never invoke live LLM calls unless requested explicitly.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy.orm import Session  # noqa: E402

from app.answering.llm import GroqLLMClient  # noqa: E402
from app.auth.scope import Scope  # noqa: E402
from app.retrieval.semantic import Embedder, vector_search  # noqa: E402

B0_SYSTEM_PROMPT = """You are a careful financial assistant answering questions about a family's
tracked documents. Answer ONLY using the provided documents. Cite document filenames and page
numbers. If required information (such as destination, tax rate, or held-period bank rate) is
missing, or if the question is outside the documents, say so clearly and do not guess.
Do not give investment advice.
"""

B1_SYSTEM_PROMPT = """You are a careful financial assistant answering questions using retrieved
document excerpts. Compute carefully and cite document filenames and page numbers.
If the excerpts do not contain enough information, or if required inputs are missing, say so
clearly and do not guess. Do not give investment advice.
"""


def run_b0_full_context(
    *,
    question: str,
    full_document_text: str,
    llm_client: GroqLLMClient,
    db: Session | None = None,
) -> dict[str, Any]:
    """B0: All permitted document text placed directly in the prompt."""
    prompt = json.dumps({"documents": full_document_text, "question": question})
    resp = llm_client.complete(
        system_prompt=B0_SYSTEM_PROMPT,
        user_prompt=prompt,
        db=db,
        temperature=0.0,
        max_tokens=400,
    )
    return {
        "system": "b0",
        "headline": resp.content.strip(),
        "tokens": resp.tokens,
        "cached": resp.cached,
    }


def run_b1_vector_rag(
    *,
    question: str,
    db: Session,
    scope: Scope,
    embedder: Embedder,
    llm_client: GroqLLMClient,
    top_k: int = 5,
) -> dict[str, Any]:
    """B1: Scoped vector-only RAG where the LLM performs arithmetic."""
    hits = vector_search(db, scope, question, embedder, limit=top_k)
    passages = [
        {"document_id": h.document_id, "page": h.page_no, "text": h.text}
        for h in hits
    ]
    prompt = json.dumps({"excerpts": passages, "question": question})
    resp = llm_client.complete(
        system_prompt=B1_SYSTEM_PROMPT,
        user_prompt=prompt,
        db=db,
        temperature=0.0,
        max_tokens=400,
    )
    return {
        "system": "b1",
        "headline": resp.content.strip(),
        "retrieved": passages,
        "tokens": resp.tokens,
        "cached": resp.cached,
    }
