"""Document upload, inspection, file download, promotion, and deletion endpoints."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.api.deps import ApiError, get_app_settings, get_db, require_scope
from app.auth.scope import Scope
from app.config import Settings
from app.ingestion.guard import (
    UploadGuardError,
    load_allowlist_hashes,
    validate_and_store_pdf,
)
from app.ingestion.pipeline import ingest_document
from app.ingestion.promote import promote_document
from app.models import (
    Account,
    Chunk,
    Conflict,
    Document,
    ExtractedField,
    ExtractedRecord,
    Member,
    TaxProfileRow,
)
from app.retrieval.semantic import index_document_chunks

router = APIRouter(tags=["documents"])


def _serialize_doc(doc: Document) -> dict[str, Any]:
    return {
        "id": doc.id,
        "member_id": doc.member_id,
        "original_name": doc.original_name,
        "sha256": doc.sha256,
        "doc_type": doc.doc_type,
        "parser_name": doc.parser_name,
        "parser_version": doc.parser_version,
        "as_of_date": doc.as_of_date,
        "page_count": doc.page_count,
        "status": doc.status,
        "status_message": doc.status_message,
        "created_at": doc.created_at,
    }


def _get_scoped_doc(db: Session, scope: Scope, document_id: str) -> Document:
    doc = db.get(Document, document_id)
    if doc is None or doc.family_id != scope.family_id:
        raise ApiError(404, "NOT_FOUND", "Document not found.")
    if scope.role != "head" and doc.member_id not in scope.member_ids:
        raise ApiError(404, "NOT_FOUND", "Document not found.")
    return doc


@router.post("/documents", status_code=201)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),  # noqa: B008
    member_id: str | None = Form(default=None),
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_app_settings),  # noqa: B008
) -> dict[str, Any]:
    limiter = getattr(request.app.state, "upload_limiter", None)
    client_ip = request.client.host if request.client else "unknown"
    if limiter is not None and not limiter.allow(client_ip):
        raise ApiError(429, "RATE_LIMITED", "Upload limit exceeded (10 uploads per hour).")
    if member_id is not None:
        member = db.get(Member, member_id)
        if member is None or member.family_id != scope.family_id:
            raise ApiError(404, "NOT_FOUND", "Member not found.")
        if not scope.can_access_member(member_id):
            raise ApiError(404, "NOT_FOUND", "Member not found.")

    content = await file.read()
    allowlist = (
        load_allowlist_hashes(settings.manifest_file) if settings.public_demo else frozenset()
    )
    try:
        guarded = validate_and_store_pdf(
            filename=file.filename or "upload.pdf",
            content=content,
            upload_dir=Path(settings.upload_dir),
            max_upload_mb=settings.max_upload_mb,
            max_pages=settings.max_upload_pages,
            public_demo=settings.public_demo,
            allowlist_hashes=allowlist,
        )
    except UploadGuardError as exc:
        raise ApiError(exc.status_code, exc.code, exc.message) from exc

    existing = db.scalar(
        select(Document).where(
            Document.family_id == scope.family_id,
            Document.sha256 == guarded.sha256,
        )
    )
    if existing is not None:
        if guarded.stored_path.exists():
            guarded.stored_path.unlink(missing_ok=True)
        raise ApiError(409, "DUPLICATE_DOCUMENT", "This PDF has already been uploaded.")

    doc = Document(
        family_id=scope.family_id,
        member_id=member_id,
        uploaded_by=scope.user_id,
        original_name=guarded.original_name,
        stored_path=str(guarded.stored_path),
        sha256=guarded.sha256,
        doc_type="pending",
        page_count=guarded.page_count,
        status="uploaded",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    summary = ingest_document(db, doc, guarded.stored_path)
    index_document_chunks(db, doc, embedder=None)
    db.refresh(doc)
    return {"document": _serialize_doc(doc), "ingestion": summary}


@router.get("/documents")
def list_documents(
    status: str | None = Query(default=None),
    doc_type: str | None = Query(default=None),
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    stmt = select(Document).where(Document.family_id == scope.family_id)
    if scope.role != "head":
        stmt = stmt.where(Document.member_id.in_(scope.member_ids))
    if status:
        stmt = stmt.where(Document.status == status)
    if doc_type:
        stmt = stmt.where(Document.doc_type == doc_type)
    docs = db.scalars(stmt.order_by(Document.created_at.desc())).all()
    return {"documents": [_serialize_doc(d) for d in docs]}


@router.get("/documents/{document_id}")
def get_document_detail(
    document_id: str,
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    doc = _get_scoped_doc(db, scope, document_id)
    records = db.scalars(
        select(ExtractedRecord).where(ExtractedRecord.document_id == doc.id)
    ).all()
    out_records = []
    for rec in records:
        fields = db.scalars(
            select(ExtractedField).where(ExtractedField.record_id == rec.id)
        ).all()
        out_records.append(
            {
                "id": rec.id,
                "record_type": rec.record_type,
                "entity_key": rec.entity_key,
                "member_id": rec.member_id,
                "fields": [
                    {
                        "id": f.id,
                        "name": f.name,
                        "raw_value": f.raw_value,
                        "normalized_value": f.normalized_value,
                        "value_type": f.value_type,
                        "page_no": f.page_no,
                        "bbox": json.loads(f.bbox_json) if f.bbox_json else None,
                        "validation_status": f.validation_status,
                        "validation_messages": (
                            json.loads(f.validation_messages_json)
                            if f.validation_messages_json
                            else []
                        ),
                    }
                    for f in fields
                ],
            }
        )
    return {"document": _serialize_doc(doc), "records": out_records}


@router.get("/documents/{document_id}/file")
def download_document_file(
    document_id: str,
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
):
    doc = _get_scoped_doc(db, scope, document_id)
    path = Path(doc.stored_path)
    if not path.exists():
        raise ApiError(404, "NOT_FOUND", "Stored PDF file not found.")
    return FileResponse(path, media_type="application/pdf", filename=doc.original_name)


@router.post("/documents/{document_id}/promote")
def promote_document_endpoint(
    document_id: str,
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    doc = _get_scoped_doc(db, scope, document_id)
    result = promote_document(db, doc)
    return result


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(
    document_id: str,
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> Response:
    doc = _get_scoped_doc(db, scope, document_id)

    # Remove FTS rows for this document's chunks.
    chunk_ids = db.scalars(select(Chunk.id).where(Chunk.document_id == doc.id)).all()
    if chunk_ids:
        for cid in chunk_ids:
            db.execute(text("DELETE FROM chunks_fts WHERE chunk_id = :cid"), {"cid": cid})

    # Remove domain rows derived exclusively from this document's records.
    rec_ids = db.scalars(
        select(ExtractedRecord.id).where(ExtractedRecord.document_id == doc.id)
    ).all()
    if rec_ids:
        db.execute(delete(Account).where(Account.source_record_id.in_(rec_ids)))
        field_ids = db.scalars(
            select(ExtractedField.id).where(ExtractedField.record_id.in_(rec_ids))
        ).all()
        if field_ids:
            db.execute(
                delete(Conflict).where(
                    Conflict.field_a_id.in_(field_ids) | Conflict.field_b_id.in_(field_ids)
                )
            )
    db.execute(delete(TaxProfileRow).where(TaxProfileRow.document_id == doc.id))

    stored = Path(doc.stored_path)
    db.delete(doc)
    db.commit()
    if stored.exists():
        stored.unlink(missing_ok=True)
    return Response(status_code=204)
