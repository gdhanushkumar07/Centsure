"""Field review, conflict resolution, and scoped records endpoints."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ApiError, get_db, require_scope
from app.auth.scope import Scope
from app.ingestion.validate import validate_field_value
from app.models import (
    Account,
    Conflict,
    Document,
    ExtractedField,
    ExtractedRecord,
    FieldReview,
    FixedDepositRow,
    Member,
    MFHoldingRow,
    utc_now,
)

router = APIRouter(tags=["review"])


class FieldReviewRequest(BaseModel):
    action: str  # confirm | correct | reject
    value: str | None = None
    reason: str | None = None


class ConflictResolveRequest(BaseModel):
    chosen_field_id: str | None = None
    reason: str


@router.post("/fields/{field_id}/review")
def review_field(
    field_id: str,
    body: FieldReviewRequest,
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    if body.action not in ("confirm", "correct", "reject"):
        raise ApiError(422, "INVALID_FIELD_VALUE", "action must be confirm, correct, or reject.")

    field = db.get(ExtractedField, field_id)
    if field is None or field.family_id != scope.family_id:
        raise ApiError(404, "NOT_FOUND", "Field not found.")

    rec = db.get(ExtractedRecord, field.record_id)
    if rec is None or (scope.role != "head" and rec.member_id not in scope.member_ids):
        raise ApiError(404, "NOT_FOUND", "Field not found.")

    old_value = field.normalized_value
    new_value = old_value
    reval_messages: list[str] = []

    if body.action == "confirm":
        field.validation_status = "confirmed"
    elif body.action == "reject":
        field.validation_status = "rejected"
    else:
        if body.value is None or not body.value.strip():
            raise ApiError(422, "INVALID_FIELD_VALUE", "value is required for action='correct'.")
        fv = validate_field_value(field.name, field.value_type, body.value.strip())
        if fv.status == "error":
            raise ApiError(422, "INVALID_FIELD_VALUE", "; ".join(fv.messages))
        field.normalized_value = body.value.strip()
        field.validation_status = "corrected"
        reval_messages = fv.messages
        field.validation_messages_json = json.dumps(reval_messages)
        new_value = field.normalized_value

    review = FieldReview(
        field_id=field.id,
        user_id=scope.user_id,
        action=body.action,
        old_value=old_value,
        new_value=new_value,
        reason=body.reason,
        created_at=utc_now(),
    )
    db.add(review)
    db.commit()
    return {
        "field": {
            "id": field.id,
            "name": field.name,
            "normalized_value": field.normalized_value,
            "validation_status": field.validation_status,
            "validation_messages": reval_messages,
        },
        "review_id": review.id,
    }


def _describe_conflict_side(db: Session, field_id: str) -> dict[str, Any] | None:
    f = db.get(ExtractedField, field_id)
    if f is None:
        return None
    rec = db.get(ExtractedRecord, f.record_id)
    doc = db.get(Document, rec.document_id) if rec else None
    return {
        "field_id": f.id,
        "raw_value": f.raw_value,
        "normalized_value": f.normalized_value,
        "document_id": doc.id if doc else None,
        "document_name": doc.original_name if doc else None,
        "page_no": f.page_no,
        "bbox": json.loads(f.bbox_json) if f.bbox_json else None,
    }


@router.get("/conflicts")
def list_conflicts(
    status: str | None = Query(default=None),
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    stmt = select(Conflict).where(Conflict.family_id == scope.family_id)
    if status:
        stmt = stmt.where(Conflict.status == status)
    conflicts = db.scalars(stmt).all()
    items = []
    for c in conflicts:
        items.append(
            {
                "id": c.id,
                "entity_key": c.entity_key,
                "field_name": c.field_name,
                "status": c.status,
                "chosen_field_id": c.chosen_field_id,
                "resolved_reason": c.resolved_reason,
                "resolved_at": c.resolved_at,
                "side_a": _describe_conflict_side(db, c.field_a_id),
                "side_b": _describe_conflict_side(db, c.field_b_id),
            }
        )
    return {"conflicts": items}


@router.post("/conflicts/{conflict_id}/resolve")
def resolve_conflict(
    conflict_id: str,
    body: ConflictResolveRequest,
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    conflict = db.get(Conflict, conflict_id)
    if conflict is None or conflict.family_id != scope.family_id:
        raise ApiError(404, "NOT_FOUND", "Conflict not found.")
    if conflict.status != "open":
        raise ApiError(409, "ALREADY_RESOLVED", "Conflict has already been resolved or dismissed.")

    if body.chosen_field_id is None:
        conflict.status = "dismissed"
    else:
        if body.chosen_field_id not in (conflict.field_a_id, conflict.field_b_id):
            raise ApiError(
                422,
                "INVALID_FIELD_VALUE",
                "chosen_field_id must match one of the conflicting fields.",
            )
        conflict.chosen_field_id = body.chosen_field_id
        conflict.status = "resolved"
        chosen = db.get(ExtractedField, body.chosen_field_id)
        if chosen is not None:
            chosen.validation_status = "confirmed"
        other_id = (
            conflict.field_b_id
            if body.chosen_field_id == conflict.field_a_id
            else conflict.field_a_id
        )
        other = db.get(ExtractedField, other_id)
        if other is not None:
            other.validation_status = "rejected"

    conflict.resolved_by = scope.user_id
    conflict.resolved_reason = body.reason
    conflict.resolved_at = utc_now()
    db.commit()
    return {
        "id": conflict.id,
        "status": conflict.status,
        "chosen_field_id": conflict.chosen_field_id,
        "resolved_reason": conflict.resolved_reason,
        "resolved_at": conflict.resolved_at,
    }


@router.get("/records")
def list_records(
    member_id: str | None = Query(default=None),
    kind: str | None = Query(default=None),
    q: str | None = Query(default=None),
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    stmt = select(Account).where(
        Account.family_id == scope.family_id,
        Account.member_id.in_(scope.member_ids),
    )
    if member_id:
        if not scope.can_access_member(member_id):
            return {"records": []}
        stmt = stmt.where(Account.member_id == member_id)
    if kind:
        stmt = stmt.where(Account.kind == kind)

    accounts = db.scalars(stmt.order_by(Account.kind, Account.institution)).all()
    q_norm = q.strip().lower() if q else None
    rows: list[dict[str, Any]] = []
    for acct in accounts:
        member = db.get(Member, acct.member_id)
        rec = db.get(ExtractedRecord, acct.source_record_id) if acct.source_record_id else None
        source_doc_id = rec.document_id if rec else None

        if acct.kind == "fd":
            fd = db.get(FixedDepositRow, acct.id)
            row = {
                "account_id": acct.id,
                "kind": "fd",
                "member_id": acct.member_id,
                "member_name": member.display_name if member else None,
                "institution": acct.institution,
                "masked_number": acct.masked_number,
                "amount_paise": fd.principal_paise if fd else acct.balance_paise,
                "rate_bps": fd.rate_bps if fd else None,
                "maturity_date": fd.maturity_date if fd else None,
                "as_of_date": acct.as_of_date,
                "source_document_id": source_doc_id,
                "source_record_id": acct.source_record_id,
            }
            if q_norm and q_norm not in json.dumps(row).lower():
                continue
            rows.append(row)
        elif acct.kind == "mf":
            holdings = db.scalars(
                select(MFHoldingRow).where(MFHoldingRow.account_id == acct.id)
            ).all()
            for h in holdings:
                row = {
                    "account_id": acct.id,
                    "kind": "mf",
                    "member_id": acct.member_id,
                    "member_name": member.display_name if member else None,
                    "institution": acct.institution,
                    "masked_number": acct.masked_number,
                    "scheme_name": h.scheme_name,
                    "amount_paise": h.market_value_paise,
                    "as_of_date": h.valuation_date,
                    "source_document_id": source_doc_id,
                    "source_record_id": acct.source_record_id,
                }
                if q_norm and q_norm not in json.dumps(row).lower():
                    continue
                rows.append(row)
        else:
            row = {
                "account_id": acct.id,
                "kind": "bank",
                "member_id": acct.member_id,
                "member_name": member.display_name if member else None,
                "institution": acct.institution,
                "masked_number": acct.masked_number,
                "amount_paise": acct.balance_paise,
                "as_of_date": acct.as_of_date,
                "source_document_id": source_doc_id,
                "source_record_id": acct.source_record_id,
            }
            if q_norm and q_norm not in json.dumps(row).lower():
                continue
            rows.append(row)

    return {"records": rows}
