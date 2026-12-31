from pathlib import Path

import pymupdf
import pytest

from app.ingestion.guard import (
    UploadGuardError,
    load_allowlist_hashes,
    validate_and_store_pdf,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_PDF = REPO_ROOT / "data" / "pdfs" / "fd_sahyadri_arjun.pdf"
MANIFEST = REPO_ROOT / "data" / "manifest.json"


def _make_pdf_bytes(pages: int = 1, encrypt: bool = False) -> bytes:
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"Page {i + 1}")
    if encrypt:
        return doc.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="owner",
            user_pw="secret",
        )
    return doc.tobytes()


def test_accepts_valid_pdf_and_strips_path_traversal(tmp_path: Path):
    raw = SAMPLE_PDF.read_bytes()
    res = validate_and_store_pdf(
        filename="../../evil/fd_sahyadri_arjun.pdf",
        content=raw,
        upload_dir=tmp_path / "uploads",
    )
    assert res.original_name == "fd_sahyadri_arjun.pdf"
    assert res.stored_path.parent == (tmp_path / "uploads").resolve()
    assert res.stored_path.name != res.original_name
    assert res.page_count == 1
    assert res.stored_path.read_bytes() == raw


def test_rejects_wrong_extension_and_magic_bytes(tmp_path: Path):
    with pytest.raises(UploadGuardError) as exc:
        validate_and_store_pdf(
            filename="notes.txt", content=b"%PDF-1.4 fake", upload_dir=tmp_path
        )
    assert exc.value.status_code == 415

    with pytest.raises(UploadGuardError) as exc:
        validate_and_store_pdf(
            filename="fake.pdf", content=b"not a pdf at all", upload_dir=tmp_path
        )
    assert exc.value.status_code == 415


def test_rejects_oversized_too_many_pages_and_encrypted(tmp_path: Path):
    raw = _make_pdf_bytes(pages=1)
    with pytest.raises(UploadGuardError) as exc:
        validate_and_store_pdf(
            filename="big.pdf",
            content=raw + (b"0" * (1024 * 1024 * 2)),
            upload_dir=tmp_path,
            max_upload_mb=1,
        )
    assert exc.value.status_code == 413

    many_pages = _make_pdf_bytes(pages=21)
    with pytest.raises(UploadGuardError) as exc:
        validate_and_store_pdf(
            filename="many.pdf", content=many_pages, upload_dir=tmp_path, max_pages=20
        )
    assert exc.value.status_code == 415

    encrypted = _make_pdf_bytes(pages=1, encrypt=True)
    with pytest.raises(UploadGuardError) as exc:
        validate_and_store_pdf(filename="enc.pdf", content=encrypted, upload_dir=tmp_path)
    assert exc.value.status_code == 415


def test_public_demo_allowlist_accepts_bundled_and_rejects_arbitrary(tmp_path: Path):
    allowlist = load_allowlist_hashes(MANIFEST)
    assert len(allowlist) == 11

    res = validate_and_store_pdf(
        filename="fd_sahyadri_arjun.pdf",
        content=SAMPLE_PDF.read_bytes(),
        upload_dir=tmp_path,
        public_demo=True,
        allowlist_hashes=allowlist,
    )
    assert res.stored_path.exists()

    with pytest.raises(UploadGuardError) as exc:
        validate_and_store_pdf(
            filename="arbitrary.pdf",
            content=_make_pdf_bytes(pages=1),
            upload_dir=tmp_path,
            public_demo=True,
            allowlist_hashes=allowlist,
        )
    assert exc.value.status_code == 415
    assert "Public demo" in exc.value.message
