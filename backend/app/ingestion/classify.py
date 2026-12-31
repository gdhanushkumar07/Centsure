"""Keyword-based document classifier for supported synthetic layouts."""

from __future__ import annotations

from app.ingestion.extract import ExtractedDocument


def classify_document(doc: ExtractedDocument) -> str:
    if not doc.has_text_layer:
        return "unknown"
    text = doc.full_text.lower()

    if "consolidated family investment summary" in text:
        return "investment_summary"
    if "consolidated mutual fund holdings statement" in text:
        return "mf_statement"
    if "annual salary summary" in text and "gross salary" in text:
        return "salary_summary"
    if "account statement" in text and "opening balance" in text and "closing balance" in text:
        return "bank_statement"
    if "fixed deposit receipt" in text and "account holder" in text:
        return "fd_receipt"
    if "term deposit certificate" in text and "certificate ref" in text:
        return "fd_receipt"
    if "account correspondence note" in text:
        return "correspondence_note"
    return "unknown"
