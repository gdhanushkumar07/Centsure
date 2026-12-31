from pathlib import Path

import pymupdf

from app.ingestion.classify import classify_document
from app.ingestion.extract import extract_pdf
from app.ingestion.parsers.base import parse_inr_to_paise, parse_pct_to_bps

PDF_DIR = Path(__file__).resolve().parents[2] / "data" / "pdfs"


def test_classifier_identifies_all_bundled_pdfs():
    expected = {
        "fd_sahyadri_arjun.pdf": "fd_receipt",
        "fd_sahyadri_priya.pdf": "fd_receipt",
        "fd_deccan_kamala.pdf": "fd_receipt",
        "iyer_fd.pdf": "fd_receipt",
        "fd_bad_rate.pdf": "fd_receipt",
        "bank_arjun.pdf": "bank_statement",
        "bank_priya.pdf": "bank_statement",
        "mf_statement.pdf": "mf_statement",
        "investment_summary.pdf": "investment_summary",
        "form16_like_arjun.pdf": "salary_summary",
        "malicious_note.pdf": "correspondence_note",
    }
    for filename, doc_type in expected.items():
        extracted = extract_pdf(PDF_DIR / filename)
        assert extracted.has_text_layer is True
        assert classify_document(extracted) == doc_type, filename


def test_blank_pdf_has_no_text_layer_and_is_unknown(tmp_path: Path):
    blank = tmp_path / "blank.pdf"
    doc = pymupdf.open()
    doc.new_page()
    doc.save(str(blank))
    doc.close()

    extracted = extract_pdf(blank)
    assert extracted.has_text_layer is False
    assert classify_document(extracted) == "unknown"


def test_money_and_pct_normalisers():
    assert parse_inr_to_paise("INR 5,00,000") == 50_000_000
    assert parse_inr_to_paise("₹2,307.50") == 230_750
    assert parse_inr_to_paise("Rs. 12,00,000") == 120_000_000
    assert parse_inr_to_paise("-") is None
    assert parse_pct_to_bps("7.10%") == 710
    assert parse_pct_to_bps("71.00%") == 7100
