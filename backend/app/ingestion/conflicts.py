"""Cross-document conflict detection (never auto-resolves disagreements)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Conflict, ExtractedField, ExtractedRecord

CONFLICT_CHECK_FIELDS = ("principal_paise", "rate_bps", "closing_balance_paise")


def _record_as_of(db: Session, record_id: str) -> str | None:
    row = db.scalar(
        select(ExtractedField.normalized_value).where(
            ExtractedField.record_id == record_id,
            ExtractedField.name == "as_of_date",
        )
    )
    return row


def detect_conflicts_for_document(db: Session, family_id: str, document_id: str) -> list[Conflict]:
    """Compare a document's keyed fields against other documents in the same family."""
    new_records = db.scalars(
        select(ExtractedRecord).where(
            ExtractedRecord.family_id == family_id,
            ExtractedRecord.document_id == document_id,
            ExtractedRecord.entity_key.is_not(None),
        )
    ).all()

    created: list[Conflict] = []
    for rec in new_records:
        assert rec.entity_key is not None
        new_as_of = _record_as_of(db, rec.id)
        new_fields = db.scalars(
            select(ExtractedField).where(
                ExtractedField.record_id == rec.id,
                ExtractedField.name.in_(CONFLICT_CHECK_FIELDS),
                ExtractedField.normalized_value.is_not(None),
            )
        ).all()
        if not new_fields:
            continue

        other_records = db.scalars(
            select(ExtractedRecord).where(
                ExtractedRecord.family_id == family_id,
                ExtractedRecord.entity_key == rec.entity_key,
                ExtractedRecord.document_id != document_id,
            )
        ).all()

        for other in other_records:
            other_as_of = _record_as_of(db, other.id)
            if new_as_of and other_as_of and new_as_of != other_as_of:
                continue

            for nf in new_fields:
                of = db.scalar(
                    select(ExtractedField).where(
                        ExtractedField.record_id == other.id,
                        ExtractedField.name == nf.name,
                        ExtractedField.normalized_value.is_not(None),
                    )
                )
                if of is None or of.normalized_value == nf.normalized_value:
                    continue

                # Avoid duplicate conflict rows for the same field pair.
                existing = db.scalar(
                    select(Conflict).where(
                        Conflict.family_id == family_id,
                        Conflict.entity_key == rec.entity_key,
                        Conflict.field_name == nf.name,
                        (
                            ((Conflict.field_a_id == of.id) & (Conflict.field_b_id == nf.id))
                            | ((Conflict.field_a_id == nf.id) & (Conflict.field_b_id == of.id))
                        ),
                    )
                )
                if existing is not None:
                    continue

                conflict = Conflict(
                    family_id=family_id,
                    entity_key=rec.entity_key,
                    field_name=nf.name,
                    field_a_id=of.id,
                    field_b_id=nf.id,
                    status="open",
                )
                db.add(conflict)
                db.flush()
                created.append(conflict)

    return created
