"""Scope-enforced repository layer. Every query filters family_id and member_ids first."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.scope import Scope
from app.models import (
    Account,
    Chunk,
    Conflict,
    Document,
    ExtractedField,
    ExtractedRecord,
    FixedDepositRow,
    Member,
    MFHoldingRow,
    TaxProfileRow,
)


@dataclass(frozen=True)
class FieldSource:
    field_id: str
    document_id: str
    document_name: str
    page_no: int | None
    bbox: list[float] | None
    raw_value: str | None
    normalized_value: str | None
    validation_status: str
    field_name: str
    member_id: str | None


@dataclass(frozen=True)
class ScopedFD:
    account_id: str
    member_id: str
    member_name: str
    institution: str
    masked_number: str
    principal_paise: int
    rate_bps: int
    payout: str
    start_date: date
    maturity_date: date
    premature_penalty_bps: int | None
    held_period_rate_bps: int | None
    as_of_date: date
    source_record_id: str | None
    source_document_id: str | None
    source_document_name: str | None
    source_field_id: str | None
    source_page_no: int | None
    source_bbox: list[float] | None


@dataclass(frozen=True)
class ScopedHolding:
    holding_id: str
    kind: str  # bank | fd | mf
    member_id: str
    member_name: str
    institution: str
    masked_number: str
    amount_paise: int
    as_of_date: date
    scheme_name: str | None = None
    source_record_id: str | None = None
    source_document_id: str | None = None
    source_document_name: str | None = None
    source_field_id: str | None = None
    source_page_no: int | None = None
    source_bbox: list[float] | None = None


def _parse_date(val: str | None, fallback: date = date(2026, 11, 30)) -> date:
    if not val:
        return fallback
    try:
        return date.fromisoformat(val)
    except ValueError:
        return fallback


def _primary_field(
    db: Session, scope: Scope, record_id: str | None, preferred_names: tuple[str, ...]
) -> ExtractedField | None:
    if not record_id:
        return None
    fields = db.scalars(
        select(ExtractedField).where(
            ExtractedField.family_id == scope.family_id,
            ExtractedField.record_id == record_id,
            ExtractedField.name.in_(preferred_names),
        )
    ).all()
    if not fields:
        return None
    by_name = {f.name: f for f in fields}
    for name in preferred_names:
        if name in by_name:
            return by_name[name]
    return fields[0]


def _doc_info(
    db: Session, scope: Scope, record_id: str | None
) -> tuple[str | None, str | None]:
    if not record_id:
        return None, None
    rec = db.get(ExtractedRecord, record_id)
    if rec is None or rec.family_id != scope.family_id:
        return None, None
    doc = db.get(Document, rec.document_id)
    if doc is None or doc.family_id != scope.family_id:
        return None, None
    return doc.id, doc.original_name


def list_members(db: Session, scope: Scope) -> list[Member]:
    return list(
        db.scalars(
            select(Member)
            .where(Member.family_id == scope.family_id, Member.id.in_(scope.member_ids))
            .order_by(Member.display_name)
        ).all()
    )


def get_member(db: Session, scope: Scope, member_id: str) -> Member | None:
    if not scope.can_access_member(member_id):
        return None
    member = db.get(Member, member_id)
    if member is None or member.family_id != scope.family_id:
        return None
    return member


def get_tax_profile_row(
    db: Session, scope: Scope, member_id: str, tax_year: str = "2026-27"
) -> TaxProfileRow | None:
    if not scope.can_access_member(member_id):
        return None
    return db.scalar(
        select(TaxProfileRow).where(
            TaxProfileRow.family_id == scope.family_id,
            TaxProfileRow.member_id == member_id,
            TaxProfileRow.tax_year == tax_year,
        )
    )


def list_holdings(
    db: Session,
    scope: Scope,
    *,
    member_id: str | None = None,
    kind: str | None = None,
) -> list[ScopedHolding]:
    if member_id is not None and not scope.can_access_member(member_id):
        return []
    stmt = select(Account).where(
        Account.family_id == scope.family_id,
        Account.member_id.in_(scope.member_ids),
    )
    if member_id is not None:
        stmt = stmt.where(Account.member_id == member_id)
    if kind is not None:
        stmt = stmt.where(Account.kind == kind)

    accounts = db.scalars(stmt.order_by(Account.kind, Account.institution)).all()
    out: list[ScopedHolding] = []
    for acct in accounts:
        mem = db.get(Member, acct.member_id)
        mem_name = mem.display_name if mem else acct.member_id
        doc_id, doc_name = _doc_info(db, scope, acct.source_record_id)

        if acct.kind == "fd":
            fd = db.get(FixedDepositRow, acct.id)
            if fd is None:
                continue
            fld = _primary_field(db, scope, acct.source_record_id, ("principal_paise",))
            out.append(
                ScopedHolding(
                    holding_id=acct.id,
                    kind="fd",
                    member_id=acct.member_id,
                    member_name=mem_name,
                    institution=acct.institution,
                    masked_number=acct.masked_number,
                    amount_paise=fd.principal_paise,
                    as_of_date=_parse_date(fd.as_of_date or acct.as_of_date),
                    source_record_id=acct.source_record_id,
                    source_document_id=doc_id,
                    source_document_name=doc_name,
                    source_field_id=fld.id if fld else None,
                    source_page_no=fld.page_no if fld else 1,
                    source_bbox=json.loads(fld.bbox_json) if fld and fld.bbox_json else None,
                )
            )
        elif acct.kind == "mf":
            rows = db.scalars(
                select(MFHoldingRow).where(
                    MFHoldingRow.family_id == scope.family_id,
                    MFHoldingRow.account_id == acct.id,
                )
            ).all()
            fld = _primary_field(db, scope, acct.source_record_id, ("market_value_paise",))
            for r in rows:
                out.append(
                    ScopedHolding(
                        holding_id=r.id,
                        kind="mf",
                        member_id=acct.member_id,
                        member_name=mem_name,
                        institution=acct.institution,
                        masked_number=acct.masked_number,
                        amount_paise=r.market_value_paise,
                        as_of_date=_parse_date(r.valuation_date),
                        scheme_name=r.scheme_name,
                        source_record_id=acct.source_record_id,
                        source_document_id=doc_id,
                        source_document_name=doc_name,
                        source_field_id=fld.id if fld else None,
                        source_page_no=fld.page_no if fld else 1,
                        source_bbox=json.loads(fld.bbox_json) if fld and fld.bbox_json else None,
                    )
                )
        elif acct.kind == "bank" and acct.balance_paise is not None:
            fld = _primary_field(db, scope, acct.source_record_id, ("closing_balance_paise",))
            out.append(
                ScopedHolding(
                    holding_id=acct.id,
                    kind="bank",
                    member_id=acct.member_id,
                    member_name=mem_name,
                    institution=acct.institution,
                    masked_number=acct.masked_number,
                    amount_paise=acct.balance_paise,
                    as_of_date=_parse_date(acct.as_of_date),
                    source_record_id=acct.source_record_id,
                    source_document_id=doc_id,
                    source_document_name=doc_name,
                    source_field_id=fld.id if fld else None,
                    source_page_no=fld.page_no if fld else 1,
                    source_bbox=json.loads(fld.bbox_json) if fld and fld.bbox_json else None,
                )
            )
    return out


def list_fixed_deposits(
    db: Session, scope: Scope, *, member_id: str | None = None
) -> list[ScopedFD]:
    if member_id is not None and not scope.can_access_member(member_id):
        return []
    stmt = select(Account).where(
        Account.family_id == scope.family_id,
        Account.member_id.in_(scope.member_ids),
        Account.kind == "fd",
    )
    if member_id is not None:
        stmt = stmt.where(Account.member_id == member_id)

    accounts = db.scalars(stmt.order_by(Account.institution, Account.masked_number)).all()
    out: list[ScopedFD] = []
    for acct in accounts:
        fd = db.get(FixedDepositRow, acct.id)
        if fd is None:
            continue
        mem = db.get(Member, acct.member_id)
        doc_id, doc_name = _doc_info(db, scope, acct.source_record_id)
        fld = _primary_field(db, scope, acct.source_record_id, ("principal_paise", "rate_bps"))
        out.append(
            ScopedFD(
                account_id=acct.id,
                member_id=acct.member_id,
                member_name=mem.display_name if mem else acct.member_id,
                institution=acct.institution,
                masked_number=acct.masked_number,
                principal_paise=fd.principal_paise,
                rate_bps=fd.rate_bps,
                payout=fd.payout or "quarterly",
                start_date=_parse_date(fd.start_date, date(2026, 4, 1)),
                maturity_date=_parse_date(fd.maturity_date, date(2027, 4, 1)),
                premature_penalty_bps=fd.premature_penalty_bps,
                held_period_rate_bps=fd.held_period_rate_bps,
                as_of_date=_parse_date(fd.as_of_date or acct.as_of_date),
                source_record_id=acct.source_record_id,
                source_document_id=doc_id,
                source_document_name=doc_name,
                source_field_id=fld.id if fld else None,
                source_page_no=fld.page_no if fld else 1,
                source_bbox=json.loads(fld.bbox_json) if fld and fld.bbox_json else None,
            )
        )
    return out


def list_open_conflicts(db: Session, scope: Scope) -> list[dict[str, Any]]:
    conflicts = db.scalars(
        select(Conflict).where(
            Conflict.family_id == scope.family_id,
            Conflict.status == "open",
        )
    ).all()
    items: list[dict[str, Any]] = []
    for c in conflicts:
        fa = db.get(ExtractedField, c.field_a_id)
        fb = db.get(ExtractedField, c.field_b_id)
        if fa is None or fb is None:
            continue
        reca = db.get(ExtractedRecord, fa.record_id)
        recb = db.get(ExtractedRecord, fb.record_id)
        if scope.role != "head":
            mem_ok = (reca and reca.member_id in scope.member_ids) or (
                recb and recb.member_id in scope.member_ids
            )
            if not mem_ok:
                continue
        doca = db.get(Document, reca.document_id) if reca else None
        docb = db.get(Document, recb.document_id) if recb else None
        items.append(
            {
                "conflict_id": c.id,
                "entity_key": c.entity_key,
                "field_name": c.field_name,
                "value_a": fa.normalized_value,
                "raw_a": fa.raw_value,
                "doc_a": doca.original_name if doca else None,
                "page_a": fa.page_no,
                "field_a_id": fa.id,
                "value_b": fb.normalized_value,
                "raw_b": fb.raw_value,
                "doc_b": docb.original_name if docb else None,
                "page_b": fb.page_no,
                "field_b_id": fb.id,
            }
        )
    return items


def list_scoped_chunks(db: Session, scope: Scope) -> list[Chunk]:
    stmt = select(Chunk).where(Chunk.family_id == scope.family_id)
    if scope.role != "head":
        stmt = stmt.where(Chunk.member_id.in_(scope.member_ids))
    return list(db.scalars(stmt).all())


def get_chunk(db: Session, scope: Scope, chunk_id: str) -> Chunk | None:
    chunk = db.get(Chunk, chunk_id)
    if chunk is None or chunk.family_id != scope.family_id:
        return None
    if scope.role != "head" and chunk.member_id not in scope.member_ids:
        return None
    return chunk


def get_field_source(db: Session, scope: Scope, field_id: str) -> FieldSource | None:
    fld = db.get(ExtractedField, field_id)
    if fld is None or fld.family_id != scope.family_id:
        return None
    rec = db.get(ExtractedRecord, fld.record_id)
    if rec is None or (scope.role != "head" and rec.member_id not in scope.member_ids):
        return None
    doc = db.get(Document, rec.document_id)
    if doc is None or doc.family_id != scope.family_id:
        return None
    return FieldSource(
        field_id=fld.id,
        document_id=doc.id,
        document_name=doc.original_name,
        page_no=fld.page_no,
        bbox=json.loads(fld.bbox_json) if fld.bbox_json else None,
        raw_value=fld.raw_value,
        normalized_value=fld.normalized_value,
        validation_status=fld.validation_status,
        field_name=fld.name,
        member_id=rec.member_id,
    )


def document_status_counts(db: Session, scope: Scope) -> dict[str, int]:
    stmt = select(Document.status, func.count()).where(Document.family_id == scope.family_id)
    if scope.role != "head":
        stmt = stmt.where(Document.member_id.in_(scope.member_ids))
    stmt = stmt.group_by(Document.status)
    return {str(status): int(cnt) for status, cnt in db.execute(stmt).all()}
