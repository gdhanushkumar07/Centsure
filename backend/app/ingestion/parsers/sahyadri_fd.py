"""Parser for Sahyadri Demo Bank key-value Fixed Deposit receipts (Layout A)."""

from __future__ import annotations

from app.ingestion.extract import ExtractedDocument
from app.ingestion.parsers.base import (
    DocumentParser,
    ParsedField,
    ParsedRecord,
    extract_kv_pairs,
    make_entity_key,
    parse_inr_to_paise,
    parse_pct_to_bps,
)

LABEL_MAP: dict[str, tuple[str, str]] = {
    "Account Holder": ("holder_name", "text"),
    "Deposit Account": ("masked_number", "text"),
    "Institution": ("institution", "text"),
    "Principal Amount": ("principal_paise", "paise"),
    "Interest Rate (p.a.)": ("rate_bps", "bps"),
    "Interest Payout": ("payout", "text"),
    "Annualised Interest": ("annual_interest_paise", "paise"),
    "Start Date": ("start_date", "date"),
    "Maturity Date": ("maturity_date", "date"),
    "Premature Closure Penalty": ("premature_penalty_bps", "bps"),
    "Held-Period Rate": ("held_period_rate_bps", "bps"),
    "As of Date": ("as_of_date", "date"),
}


class SahyadriFDParser(DocumentParser):
    name = "sahyadri_fd_kv"
    version = "1.0"

    def can_parse(self, doc: ExtractedDocument) -> bool:
        if not doc.pages:
            return False
        text = doc.pages[0].text.lower()
        return "fixed deposit receipt" in text and "account holder" in text

    def extract(self, doc: ExtractedDocument) -> list[ParsedRecord]:
        page = doc.pages[0]
        fields: list[ParsedField] = []
        values: dict[str, str | None] = {}

        for label, raw, bbox in extract_kv_pairs(page, label_x_max=250.0):
            spec = LABEL_MAP.get(label)
            if not spec:
                continue
            field_name, value_type = spec
            if value_type == "paise":
                parsed = parse_inr_to_paise(raw)
                norm = str(parsed) if parsed is not None else None
            elif value_type == "bps":
                parsed_bps = parse_pct_to_bps(raw)
                norm = str(parsed_bps) if parsed_bps is not None else None
            elif field_name == "payout":
                norm = raw.strip().lower()
            else:
                norm = raw.strip()

            values[field_name] = norm
            fields.append(
                ParsedField(
                    name=field_name,
                    raw_value=raw,
                    normalized_value=norm,
                    value_type=value_type,
                    page_no=page.page_no,
                    bbox=bbox,
                )
            )

        inst = values.get("institution") or ""
        masked = values.get("masked_number") or ""
        entity_key = make_entity_key(inst, "fd", masked) if inst and masked else None
        return [
            ParsedRecord(
                record_type="fd",
                entity_key=entity_key,
                member_name=values.get("holder_name"),
                fields=fields,
            )
        ]
