"""Parser for Consolidated Mutual Fund Holdings Statement PDFs."""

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

VAL_DATE_RE = re.compile(r"Valuation Date:\s*(\d{4}-\d{2}-\d{2})")


class MFStatementParser(DocumentParser):
    name = "mf_holdings_table"
    version = "1.0"

    def can_parse(self, doc: ExtractedDocument) -> bool:
        if not doc.pages:
            return False
        return "consolidated mutual fund holdings statement" in doc.pages[0].text.lower()

    def extract(self, doc: ExtractedDocument) -> list[ParsedRecord]:
        page = doc.pages[0]
        vm = VAL_DATE_RE.search(page.text)
        val_date = vm.group(1) if vm else ""
        records: list[ParsedRecord] = []

        for words in page.lines(y_tolerance=3.0):
            non_wm = [w for w in words if w.text != "SYNTHETIC"]
            if not non_wm:
                continue
            txt = line_text(non_wm)
            if txt.startswith("Total Mutual Fund Holdings"):
                amt_ws = [w for w in non_wm if w.x0 >= 455.0]
                amt_raw = line_text(amt_ws).strip()
                amt_val = parse_inr_to_paise(amt_raw)
                records.append(
                    ParsedRecord(
                        record_type="mf_total",
                        entity_key="family:mf:total",
                        member_name=None,
                        fields=[
                            ParsedField(
                                "printed_total_paise",
                                amt_raw,
                                str(amt_val) if amt_val is not None else None,
                                "paise",
                                page.page_no,
                                union_bbox(amt_ws),
                            ),
                            ParsedField("valuation_date", val_date, val_date, "date", page.page_no),
                        ],
                    )
                )
                continue

            if "FOLIO-" not in txt:
                continue

            member_ws = [w for w in non_wm if w.x0 < 110.0]
            folio_ws = [w for w in non_wm if 110.0 <= w.x0 < 175.0]
            scheme_ws = [w for w in non_wm if 175.0 <= w.x0 < 345.0]
            units_ws = [w for w in non_wm if 345.0 <= w.x1 <= 398.0 and w.x0 >= 340.0]
            nav_ws = [w for w in non_wm if 398.0 < w.x1 <= 460.0 and w.x0 >= 395.0]
            val_ws = [w for w in non_wm if w.x1 > 460.0 and w.x0 >= 455.0]

            member_short = line_text(member_ws).strip()
            folio = line_text(folio_ws).strip()
            scheme = line_text(scheme_ws).strip()
            units_raw = line_text(units_ws).strip()
            nav_raw = line_text(nav_ws).strip()
            val_raw = line_text(val_ws).strip()
            val_paise = parse_inr_to_paise(val_raw)
            nav_paise = parse_inr_to_paise(nav_raw)
            inst = "Sahyadri Demo AMC" if "1102" in folio else "Deccan Demo AMC"
            entity_key = make_entity_key(inst, "mf", folio)

            records.append(
                ParsedRecord(
                    record_type="mf_holding",
                    entity_key=entity_key,
                    member_name=member_short,
                    fields=[
                        ParsedField(
                            "member_name",
                            member_short,
                            member_short,
                            "text",
                            page.page_no,
                            union_bbox(member_ws),
                        ),
                        ParsedField("institution", inst, inst, "text", page.page_no),
                        ParsedField(
                            "masked_number",
                            folio,
                            folio,
                            "text",
                            page.page_no,
                            union_bbox(folio_ws),
                        ),
                        ParsedField(
                            "scheme_name",
                            scheme,
                            scheme,
                            "text",
                            page.page_no,
                            union_bbox(scheme_ws),
                        ),
                        ParsedField(
                            "units",
                            units_raw,
                            units_raw,
                            "decimal",
                            page.page_no,
                            union_bbox(units_ws),
                        ),
                        ParsedField(
                            "nav_paise",
                            nav_raw,
                            str(nav_paise) if nav_paise is not None else None,
                            "paise",
                            page.page_no,
                            union_bbox(nav_ws),
                        ),
                        ParsedField(
                            "market_value_paise",
                            val_raw,
                            str(val_paise) if val_paise is not None else None,
                            "paise",
                            page.page_no,
                            union_bbox(val_ws),
                        ),
                        ParsedField("valuation_date", val_date, val_date, "date", page.page_no),
                    ],
                )
            )

        return records
