"""Parser for Consolidated Family Investment Summary table PDFs."""

from __future__ import annotations

import re

from app.ingestion.extract import ExtractedDocument
from app.ingestion.parsers.base import (
    DocumentParser,
    ParsedField,
    ParsedRecord,
    line_text,
    make_entity_key,
    parse_inr_to_paise,
    union_bbox,
)

AS_OF_RE = re.compile(r"As of Date:\s*(\d{4}-\d{2}-\d{2})")
KIND_MAP = {"FD": "fd", "MF": "mf", "Bank": "bank"}


class InvestmentSummaryParser(DocumentParser):
    name = "investment_summary_table"
    version = "1.0"

    def can_parse(self, doc: ExtractedDocument) -> bool:
        if not doc.pages:
            return False
        return "consolidated family investment summary" in doc.pages[0].text.lower()

    def extract(self, doc: ExtractedDocument) -> list[ParsedRecord]:
        page = doc.pages[0]
        am = AS_OF_RE.search(page.text)
        as_of = am.group(1) if am else ""
        records: list[ParsedRecord] = []

        for words in page.lines(y_tolerance=3.0):
            non_wm = [w for w in words if w.text != "SYNTHETIC"]
            if not non_wm:
                continue
            first = non_wm[0].text
            if first not in KIND_MAP:
                continue
            kind = KIND_MAP[first]
            member_ws = [w for w in non_wm if 105.0 <= w.x0 < 205.0]
            inst_ws = [w for w in non_wm if 205.0 <= w.x0 < 345.0]
            ref_ws = [w for w in non_wm if 345.0 <= w.x0 < 445.0]
            val_ws = [w for w in non_wm if w.x0 >= 445.0]

            member_name = line_text(member_ws).strip()
            inst = line_text(inst_ws).strip()
            ref = line_text(ref_ws).strip()
            val_raw = line_text(val_ws).strip()
            val_paise = parse_inr_to_paise(val_raw)
            entity_key = make_entity_key(inst, kind, ref)

            # Use the canonical field name per asset kind so conflict detection matches receipts.
            amt_field_name = {
                "fd": "principal_paise",
                "mf": "market_value_paise",
                "bank": "closing_balance_paise",
            }[kind]

            records.append(
                ParsedRecord(
                    record_type=f"summary_{kind}",
                    entity_key=entity_key,
                    member_name=member_name or None,
                    fields=[
                        ParsedField("holder_name", member_name, member_name, "text", page.page_no),
                        ParsedField("institution", inst, inst, "text", page.page_no),
                        ParsedField("masked_number", ref, ref, "text", page.page_no),
                        ParsedField("as_of_date", as_of, as_of, "date", page.page_no),
                        ParsedField(
                            amt_field_name,
                            val_raw,
                            str(val_paise) if val_paise is not None else None,
                            "paise",
                            page.page_no,
                            union_bbox(val_ws),
                        ),
                    ],
                )
            )

        return records
