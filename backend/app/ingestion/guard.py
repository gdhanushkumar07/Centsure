"""Upload guard enforcing PDF type, size, magic bytes, page limit, and public-demo allowlist."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import pymupdf

PDF_MAGIC = b"%PDF-"


class UploadGuardError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class GuardedUpload:
    sha256: str
    original_name: str
    stored_path: Path
    page_count: int
    size_bytes: int


def sanitize_filename(raw_name: str) -> str:
    """Drop directory components and path-traversal segments; keep basename only."""
    cleaned = raw_name.replace("\\", "/").split("/")[-1].strip()
    if not cleaned or cleaned in (".", ".."):
        return "document.pdf"
    return cleaned


def load_allowlist_hashes(manifest_path: Path) -> frozenset[str]:
    if not manifest_path.exists():
        return frozenset()
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = raw.get("files", [])
    return frozenset(item["sha256"] for item in files if "sha256" in item)


def validate_and_store_pdf(
    *,
    filename: str,
    content: bytes,
    upload_dir: Path,
    max_upload_mb: int = 5,
    max_pages: int = 20,
    public_demo: bool = False,
    allowlist_hashes: frozenset[str] = frozenset(),
) -> GuardedUpload:
    safe_name = sanitize_filename(filename)

    if not safe_name.lower().endswith(".pdf"):
        raise UploadGuardError(415, "UNSUPPORTED_FILE", "Only .pdf files are accepted.")

    max_bytes = max_upload_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise UploadGuardError(
            413, "FILE_TOO_LARGE", f"PDF must be {max_upload_mb} MB or smaller."
        )

    if len(content) < len(PDF_MAGIC) or not content.startswith(PDF_MAGIC):
        raise UploadGuardError(415, "UNSUPPORTED_FILE", "File does not have a valid PDF header.")

    sha256 = hashlib.sha256(content).hexdigest()

    if public_demo and sha256 not in allowlist_hashes:
        raise UploadGuardError(
            415,
            "UNSUPPORTED_FILE",
            "Public demo mode accepts bundled synthetic sample PDFs only.",
        )

    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
    except Exception as exc:
        raise UploadGuardError(415, "UNSUPPORTED_FILE", "Could not open PDF document.") from exc

    try:
        if doc.is_encrypted:
            raise UploadGuardError(
                415, "UNSUPPORTED_FILE", "Encrypted PDF files are not supported."
            )
        page_count = doc.page_count
        if page_count < 1:
            raise UploadGuardError(415, "UNSUPPORTED_FILE", "PDF contains no pages.")
        if page_count > max_pages:
            raise UploadGuardError(
                415, "UNSUPPORTED_FILE", f"PDF must have {max_pages} pages or fewer."
            )
    finally:
        doc.close()

    upload_dir.mkdir(parents=True, exist_ok=True)
    stored_path = (upload_dir / f"{uuid4()}.pdf").resolve()
    if stored_path.parent != upload_dir.resolve():
        raise UploadGuardError(400, "VALIDATION_ERROR", "Invalid storage path.")
    stored_path.write_bytes(content)

    return GuardedUpload(
        sha256=sha256,
        original_name=safe_name,
        stored_path=stored_path,
        page_count=page_count,
        size_bytes=len(content),
    )
