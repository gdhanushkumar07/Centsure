"""Promote validated/human-reviewed staging records into domain tables."""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import (
    Account,
    BankTransactionRow,
    Conflict,
    Document,
    ExtractedField,
    ExtractedRecord,
    FixedDepositRow,
    MFHoldingRow,
    TaxProfileRow,
    utc_now,
)

PROMOTABLE_STATUSES = {"passed", "confirmed", "corrected"}


def promote_document(db: Session, document: Document) -> dict:
    """Promote safe records for one document; block any record with errors or open conflicts."""
    records = db.scalars(
        select(ExtractedRecord).where(
            ExtractedRecord.document_id == document.id,
            ExtractedRecord.family_id == document.family_id,
        )
    ).all()

    promoted = {
        "accounts": 0,
        "fixed_deposits": 0,
        "mf_holdings": 0,
        "bank_txns": 0,
        "tax_profiles": 0,
    }
    blocked_fields: list[dict[str, str]] = []

    bank_account_map: dict[str, Account] = {}
    bank_account_records = [r for r in records if r.record_type == "bank_account"]
    other_records = [r for r in records if r.record_type != "bank_account"]

    for rec in [*bank_account_records, *other_records]:
        if rec.record_type.startswith("summary_") or rec.record_type == "mf_total":
            # Summary rows participate in conflict detection and total validation only.
            continue

        fields = db.scalars(
            select(ExtractedField).where(ExtractedField.record_id == rec.id)
        ).all()
        fmap = {f.name: f for f in fields}

        # Block promotion if any non-warning field has error/rejected status.
        bad = [
            f
            for f in fields
            if f.validation_status not in PROMOTABLE_STATUSES
            and not (f.name == "held_period_rate_bps" and f.validation_status == "warning")
        ]
        if bad:
            for f in bad:
                blocked_fields.append(
                    {"field_id": f.id, "name": f.name, "reason": f"status={f.validation_status}"}
                )
            continue

        # Block promotion if this entity has an open conflict.
        if rec.entity_key:
            open_conflict = db.scalar(
                select(Conflict).where(
                    Conflict.family_id == document.family_id,
                    Conflict.entity_key == rec.entity_key,
                    Conflict.status == "open",
                )
            )
            if open_conflict is not None:
                blocked_fields.append(
                    {
                        "field_id": open_conflict.field_a_id,
                        "name": open_conflict.field_name,
                        "reason": "open_conflict",
                    }
                )
                continue

        if rec.record_type == "fd" and rec.member_id:
            inst = fmap["institution"].normalized_value or ""
            masked = fmap["masked_number"].normalized_value or ""
            principal = int(fmap["principal_paise"].normalized_value or "0")
            rate_bps = int(fmap["rate_bps"].normalized_value or "0")
            acct = _upsert_account(
                db,
                family_id=document.family_id,
                member_id=rec.member_id,
                institution=inst,
                kind="fd",
                masked_number=masked,
                balance_paise=principal,
                as_of_date=fmap["as_of_date"].normalized_value if "as_of_date" in fmap else None,
                source_record_id=rec.id,
            )
            promoted["accounts"] += 1

            fd_row = db.get(FixedDepositRow, acct.id)
            if fd_row is None:
                fd_row = FixedDepositRow(
                    account_id=acct.id,
                    principal_paise=principal,
                    rate_bps=rate_bps,
                )
                db.add(fd_row)
            fd_row.principal_paise = principal
            fd_row.rate_bps = rate_bps
            fd_row.payout = fmap["payout"].normalized_value if "payout" in fmap else None
            fd_row.start_date = (
                fmap["start_date"].normalized_value if "start_date" in fmap else None
            )
            fd_row.maturity_date = (
                fmap["maturity_date"].normalized_value if "maturity_date" in fmap else None
            )
            fd_row.premature_penalty_bps = (
                int(fmap["premature_penalty_bps"].normalized_value)
                if "premature_penalty_bps" in fmap
                and fmap["premature_penalty_bps"].normalized_value
                else None
            )
            fd_row.held_period_rate_bps = (
                int(fmap["held_period_rate_bps"].normalized_value)
                if "held_period_rate_bps" in fmap and fmap["held_period_rate_bps"].normalized_value
                else None
            )
            fd_row.as_of_date = (
                fmap["as_of_date"].normalized_value if "as_of_date" in fmap else None
            )
            promoted["fixed_deposits"] += 1

        elif rec.record_type == "bank_account" and rec.member_id:
            inst = fmap["institution"].normalized_value or ""
            masked = fmap["masked_number"].normalized_value or ""
            closing = int(fmap["closing_balance_paise"].normalized_value or "0")
            as_of = fmap["as_of_date"].normalized_value if "as_of_date" in fmap else None
            acct = _upsert_account(
                db,
                family_id=document.family_id,
                member_id=rec.member_id,
                institution=inst,
                kind="bank",
                masked_number=masked,
                balance_paise=closing,
                as_of_date=as_of,
                source_record_id=rec.id,
            )
            # Refresh transactions cleanly on re-promotion.
            db.execute(
                delete(BankTransactionRow).where(BankTransactionRow.account_id == acct.id)
            )
            if rec.entity_key:
                bank_account_map[rec.entity_key] = acct
            promoted["accounts"] += 1

        elif rec.record_type == "bank_txn" and rec.entity_key in bank_account_map:
            acct = bank_account_map[rec.entity_key]
            date_f = fmap["txn_date"]
            db.add(
                BankTransactionRow(
                    account_id=acct.id,
                    family_id=document.family_id,
                    txn_date=date_f.normalized_value or "",
                    description=fmap["description"].normalized_value,
                    debit_paise=int(fmap["debit_paise"].normalized_value or "0"),
                    credit_paise=int(fmap["credit_paise"].normalized_value or "0"),
                    balance_paise=int(fmap["balance_paise"].normalized_value or "0"),
                    page_no=date_f.page_no,
                    bbox_json=date_f.bbox_json,
                )
            )
            promoted["bank_txns"] += 1

        elif rec.record_type == "mf_holding" and rec.member_id:
            inst = fmap["institution"].normalized_value or ""
            folio = fmap["masked_number"].normalized_value or ""
            val_paise = int(fmap["market_value_paise"].normalized_value or "0")
            val_date = fmap["valuation_date"].normalized_value or ""
            acct = _upsert_account(
                db,
                family_id=document.family_id,
                member_id=rec.member_id,
                institution=inst,
                kind="mf",
                masked_number=folio,
                balance_paise=None,
                as_of_date=val_date,
                source_record_id=rec.id,
            )
            existing_mf = db.scalar(
                select(MFHoldingRow).where(
                    MFHoldingRow.account_id == acct.id,
                    MFHoldingRow.scheme_name == (fmap["scheme_name"].normalized_value or ""),
                    MFHoldingRow.valuation_date == val_date,
                )
            )
            if existing_mf is None:
                db.add(
                    MFHoldingRow(
                        account_id=acct.id,
                        family_id=document.family_id,
                        scheme_name=fmap["scheme_name"].normalized_value or "",
                        units=fmap["units"].normalized_value,
                        nav=fmap["nav_paise"].raw_value,
                        market_value_paise=val_paise,
                        valuation_date=val_date,
                    )
                )
                promoted["mf_holdings"] += 1

        elif rec.record_type == "salary_summary" and rec.member_id:
            tax_year = fmap["tax_year"].normalized_value or "2026-27"
            tp = db.scalar(
                select(TaxProfileRow).where(
                    TaxProfileRow.member_id == rec.member_id,
                    TaxProfileRow.tax_year == tax_year,
                )
            )
            if tp is None:
                tp = TaxProfileRow(
                    family_id=document.family_id,
                    member_id=rec.member_id,
                    tax_year=tax_year,
                    source="document",
                )
                db.add(tp)
            tp.regime = fmap["regime"].normalized_value if "regime" in fmap else tp.regime
            tp.salary_gross_paise = int(fmap["salary_gross_paise"].normalized_value or "0")
            tp.has_special_rate_income = (
                int(fmap["special_rate_income"].normalized_value or "0")
                if "special_rate_income" in fmap
                else 0
            )
            tp.source = "document"
            tp.document_id = document.id
            tp.updated_at = utc_now()
            promoted["tax_profiles"] += 1

    db.flush()
    if not blocked_fields:
        document.status = "ready"
    else:
        document.status = "needs_review"
    db.commit()
    return {"promoted": promoted, "blocked_fields": blocked_fields, "status": document.status}


def _upsert_account(
    db: Session,
    *,
    family_id: str,
    member_id: str,
    institution: str,
    kind: str,
    masked_number: str,
    balance_paise: int | None,
    as_of_date: str | None,
    source_record_id: str,
) -> Account:
    acct = db.scalar(
        select(Account).where(
            Account.family_id == family_id,
            Account.institution == institution,
            Account.kind == kind,
            Account.masked_number == masked_number,
        )
    )
    if acct is None:
        acct = Account(
            family_id=family_id,
            member_id=member_id,
            institution=institution,
            kind=kind,
            masked_number=masked_number,
            balance_paise=balance_paise,
            as_of_date=as_of_date,
            source_record_id=source_record_id,
            created_at=utc_now(),
        )
        db.add(acct)
        db.flush()
    else:
        acct.member_id = member_id
        acct.balance_paise = balance_paise
        acct.as_of_date = as_of_date
        acct.source_record_id = source_record_id
        db.flush()
    return acct
