"""Chat sessions, answering, citation receipt (/sources), and /overview endpoints."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.answering.llm import GroqLLMClient
from app.answering.pipeline import ENGINE_VERSION, answer_question
from app.api.deps import ApiError, get_app_settings, get_db, require_scope
from app.auth.scope import Scope
from app.config import Settings
from app.engine.holdings import allocation, total_assets
from app.engine.money import format_inr
from app.engine.rules import RuleSet, load_rules
from app.models import (
    CalculationRun,
    ChatMessage,
    ChatSession,
    Citation,
    RetrievalResult,
    User,
    utc_now,
)
from app.retrieval import repository as repo
from app.retrieval import structured

router = APIRouter(tags=["chat"])


class AskRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    supplied: dict[str, Any] = Field(default_factory=dict)


def _get_rules(request: Request, settings: Settings) -> RuleSet | None:
    override = getattr(request.app.state, "rules_override", None)
    if override is not None:
        return override
    if not settings.rules_file.exists():
        return None
    try:
        return load_rules(settings.rules_file)
    except Exception:
        return None


def _get_llm_client(request: Request, settings: Settings) -> GroqLLMClient:
    override = getattr(request.app.state, "llm_client_override", None)
    if override is not None:
        return override
    return GroqLLMClient(
        api_key=settings.groq_api_key,
        model=settings.llm_model,
        enabled=settings.llm_enabled,
    )


@router.get("/overview")
def get_overview(
    member_id: str | None = Query(default=None),
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    if member_id and not scope.can_access_member(member_id):
        raise ApiError(404, "NOT_FOUND", "Member not found.")

    holdings = repo.list_holdings(db, scope, member_id=member_id)
    doc_counts = repo.document_status_counts(db, scope)
    open_conflicts = repo.list_open_conflicts(db, scope)

    if not holdings:
        return {
            "total": {"paise": 0, "display": format_inr(0)},
            "allocation": {"fd": "0.00", "mf": "0.00", "bank": "0.00"},
            "document_counts": doc_counts,
            "open_conflicts": len(open_conflicts),
            "holding_count": 0,
            "calculation_trace": [],
            "scope_note": "Tracked financial assets (bank, FD, mutual fund) only.",
        }

    eng = [structured.to_engine_holding(h) for h in holdings]
    tot = total_assets(eng)
    alloc = allocation(eng)
    assert isinstance(alloc.value, dict)
    buckets = alloc.value["buckets"]
    return {
        "total": {"paise": int(tot.value), "display": format_inr(int(tot.value))},  # type: ignore[arg-type]
        "allocation": {k: buckets[k]["percent"] for k in ("fd", "mf", "bank")},
        "totals_by_kind": {
            k: {
                "paise": buckets[k]["amount_paise"],
                "display": format_inr(buckets[k]["amount_paise"]),
            }
            for k in ("fd", "mf", "bank")
        },
        "document_counts": doc_counts,
        "open_conflicts": len(open_conflicts),
        "holding_count": len(holdings),
        "calculation_trace": [
            {"label": s.label, "expression": s.expression, "value": s.value_text}
            for s in alloc.steps
        ],
        "scope_note": "Tracked financial assets (bank, FD, mutual fund) only.",
    }


@router.post("/chat/sessions", status_code=201)
def create_session(
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    sess = ChatSession(family_id=scope.family_id, user_id=scope.user_id, created_at=utc_now())
    db.add(sess)
    db.commit()
    db.refresh(sess)
    return {"session_id": sess.id, "created_at": sess.created_at}


@router.get("/chat/sessions/{session_id}")
def get_session(
    session_id: str,
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    sess = db.get(ChatSession, session_id)
    if sess is None or sess.family_id != scope.family_id or sess.user_id != scope.user_id:
        raise ApiError(404, "NOT_FOUND", "Chat session not found.")
    msgs = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.session_id == sess.id)
        .order_by(ChatMessage.created_at)
    ).all()
    return {
        "session_id": sess.id,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "intent": m.intent,
                "status": m.status,
                "answer": json.loads(m.answer_json) if m.answer_json else None,
                "created_at": m.created_at,
            }
            for m in msgs
        ],
    }


@router.post("/chat/sessions/{session_id}/messages")
def post_message(
    session_id: str,
    body: AskRequest,
    request: Request,
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_app_settings),  # noqa: B008
) -> dict[str, Any]:
    sess = db.get(ChatSession, session_id)
    if sess is None or sess.family_id != scope.family_id or sess.user_id != scope.user_id:
        raise ApiError(404, "NOT_FOUND", "Chat session not found.")

    limiter = getattr(request.app.state, "chat_limiter", None)
    client_ip = request.client.host if request.client else "unknown"
    if limiter is not None and not limiter.allow(client_ip):
        raise ApiError(429, "RATE_LIMITED", "Chat limit exceeded (10 requests per minute).")

    user_msg = ChatMessage(
        session_id=sess.id,
        role="user",
        content=body.text,
        created_at=utc_now(),
    )
    db.add(user_msg)
    db.flush()

    caller_user = db.get(User, scope.user_id)
    rules = _get_rules(request, settings)
    llm_client = _get_llm_client(request, settings)
    embedder = getattr(request.app.state, "embedder_override", None)

    answer, retrieval_log, calc_log, latency_ms, tokens = answer_question(
        db=db,
        scope=scope,
        text=body.text,
        supplied=body.supplied,
        rules=rules,
        llm_client=llm_client,
        embedder=embedder,
        caller_member_id=caller_user.member_id if caller_user else None,
    )

    asst_msg = ChatMessage(
        session_id=sess.id,
        role="assistant",
        content=answer["headline"],
        intent=answer["intent"],
        status=answer["status"],
        answer_json=json.dumps(answer),
        verifier_json=json.dumps(answer["checks"]),
        latency_ms=latency_ms,
        tokens=tokens,
        created_at=utc_now(),
    )
    db.add(asst_msg)
    db.flush()

    for r in retrieval_log:
        db.add(
            RetrievalResult(
                message_id=asst_msg.id,
                method=r["method"],
                source_type=r["source_type"],
                source_id=r["source_id"],
                rank=r["rank"],
                score=r["score"],
            )
        )
    for c in calc_log:
        db.add(
            CalculationRun(
                message_id=asst_msg.id,
                formula_id=c["formula_id"],
                inputs_json=json.dumps(c["inputs"]),
                output_json=json.dumps(c["output"]),
                rules_version=c.get("rules_version"),
                engine_version=ENGINE_VERSION,
            )
        )

    citation_rows: list[dict[str, Any]] = []
    for item in answer["citations"]:
        cit_row = Citation(
            message_id=asst_msg.id,
            marker=item["marker"],
            kind=item["kind"],
            source_id=item["source_id"],
            snapshot_json=json.dumps(item),
        )
        db.add(cit_row)
        db.flush()
        enriched = dict(item)
        enriched["citation_id"] = cit_row.id
        citation_rows.append(enriched)

    answer["citations"] = citation_rows
    answer["message_id"] = asst_msg.id
    asst_msg.answer_json = json.dumps(answer)
    db.commit()
    return answer


@router.get("/sources/{citation_id}")
def get_source_receipt(
    citation_id: str,
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    cit = db.get(Citation, citation_id)
    if cit is None:
        raise ApiError(404, "NOT_FOUND", "Citation not found.")
    msg = db.get(ChatMessage, cit.message_id)
    sess = db.get(ChatSession, msg.session_id) if msg else None
    if sess is None or sess.family_id != scope.family_id:
        raise ApiError(404, "NOT_FOUND", "Citation not found.")
    if scope.role != "head" and sess.user_id != scope.user_id:
        raise ApiError(404, "NOT_FOUND", "Citation not found.")

    snapshot = json.loads(cit.snapshot_json)
    return {
        "citation_id": cit.id,
        "marker": cit.marker,
        "kind": cit.kind,
        "source_id": cit.source_id,
        "snapshot": snapshot,
    }
