"""Parser for synthetic Form-16-like annual salary summary PDFs."""

from __future__ import annotations

from app.ingestion.extract import ExtractedDocument
from app.ingestion.parsers.base import (
    DocumentParser,
    ParsedField,
    ParsedRecord,
    extract_kv_pairs,
    parse_inr_to_paise,
)

LABEL_MAP: dict[str, tuple[str, str]] = {
    "Employee Name": ("holder_name", "text"),
    "Tax Year": ("tax_year", "text"),
    "Residential Status": ("residential_status", "text"),
    "Selected Tax Regime": ("regime", "text"),
    "Gross Salary": ("salary_gross_paise", "paise"),
    "Special-Rate Income": ("special_rate_income", "text"),
    "As of Date": ("as_of_date", "date"),
}


class SalarySummaryParser(DocumentParser):
    name = "form16_like_kv"
    version = "1.0"

    def can_parse(self, doc: ExtractedDocument) -> bool:
        if not doc.pages:
            return False
        text = doc.pages[0].text.lower()
        return "annual salary summary" in text and "gross salary" in text

    def extract(self, doc: ExtractedDocument) -> list[ParsedRecord]:
        page = doc.pages[0]
        fields: list[ParsedField] = []
        values: dict[str, str | None] = {}

        for label, raw, bbox in extract_kv_pairs(page, label_x_max=250.0):
            spec = LABEL_MAP.get(label)
            if not spec:
                continue
            name, value_type = spec
            if value_type == "paise":
                parsed = parse_inr_to_paise(raw)
                norm = str(parsed) if parsed is not None else None
            elif name == "regime":
                norm = raw.strip().lower()
            elif name == "special_rate_income":
                norm = "0" if "none" in raw.lower() else "1"
            else:
                norm = raw.strip()
            values[name] = norm
            fields.append(
                ParsedField(
                    name=name,
                    raw_value=raw,
                    normalized_value=norm,
                    value_type=value_type,
                    page_no=page.page_no,
                    bbox=bbox,
                )
            )

        return [
            ParsedRecord(
                record_type="salary_summary",
                entity_key=None,
                member_name=values.get("holder_name"),
                fields=fields,
            )
        ]
