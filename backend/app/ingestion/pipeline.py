"""Ingestion pipeline: extract -> classify -> parse -> validate -> stage -> conflicts."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingestion.classify import classify_document
from app.ingestion.conflicts import detect_conflicts_for_document
from app.ingestion.extract import extract_pdf
from app.ingestion.parsers.registry import select_parser
from app.ingestion.validate import resolve_member_id, validate_records
from app.models import Document, ExtractedField, ExtractedRecord, Member, Page


def ingest_document(db: Session, document: Document, pdf_path: Path) -> dict:
    extracted = extract_pdf(pdf_path)
    document.page_count = len(extracted.pages)

    for p in extracted.pages:
        db.add(
            Page(
                document_id=document.id,
                page_no=p.page_no,
                text=p.text,
                width=p.width,
                height=p.height,
            )
        )

    if not extracted.has_text_layer:
        document.doc_type = "unknown"
        document.status = "needs_review"
        document.status_message = "No selectable text layer detected; OCR is not enabled in MVP."
        db.commit()
        return {"doc_type": "unknown", "status": "needs_review", "records": 0, "conflicts": 0}

    document.doc_type = classify_document(extracted)
    parser = select_parser(extracted)
    if parser is None:
        document.status = "needs_review"
        document.status_message = (
            "Unrecognized layout; stored for manual review or correspondence text retrieval."
        )
        db.commit()
        return {
            "doc_type": document.doc_type,
            "status": "needs_review",
            "records": 0,
            "conflicts": 0,
        }

    document.parser_name = parser.name
    document.parser_version = parser.version
    parsed_records = parser.extract(extracted)

    members = db.scalars(select(Member).where(Member.family_id == document.family_id)).all()
    members_by_name = {m.display_name.lower(): m.id for m in members}
    validations, doc_messages = validate_records(parsed_records, members_by_name)

    has_error = bool(doc_messages)
    for rec, fvals in zip(parsed_records, validations, strict=True):
        matched_member_id = (
            resolve_member_id(rec.member_name, members_by_name) or document.member_id
        )
        rec_row = ExtractedRecord(
            family_id=document.family_id,
            member_id=matched_member_id,
            document_id=document.id,
            record_type=rec.record_type,
            entity_key=rec.entity_key,
        )
        db.add(rec_row)
        db.flush()

        for f in rec.fields:
            fv = fvals[f.name]
            if fv.status == "error":
                has_error = True
            if f.name == "as_of_date" and f.normalized_value and not document.as_of_date:
                document.as_of_date = f.normalized_value
            db.add(
                ExtractedField(
                    record_id=rec_row.id,
                    family_id=document.family_id,
                    name=f.name,
                    raw_value=f.raw_value,
                    normalized_value=f.normalized_value,
                    value_type=f.value_type,
                    page_no=f.page_no,
                    bbox_json=f.bbox_json,
                    validation_status=fv.status,
                    validation_messages_json=fv.messages_json,
                )
            )

    db.flush()
    conflicts = detect_conflicts_for_document(db, document.family_id, document.id)
    if conflicts:
        has_error = True
        document.status_message = f"Detected {len(conflicts)} open conflict(s) with existing data."
    elif has_error:
        document.status_message = "One or more extracted fields require review."
    else:
        document.status_message = None

    document.status = "needs_review" if has_error else "extracted"
    db.commit()
    return {
        "doc_type": document.doc_type,
        "status": document.status,
        "records": len(parsed_records),
        "conflicts": len(conflicts),
    }
