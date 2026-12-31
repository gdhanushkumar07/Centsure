"""Parser for multi-page Sahyadri Demo Bank account statements."""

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

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HOLDER_RE = re.compile(
    r"Holder:\s*(.+?)\s*\|\s*Account:\s*(\S+)\s*\|\s*As of:\s*(\d{4}-\d{2}-\d{2})"
)
OPEN_CLOSE_RE = re.compile(
    r"Opening Balance:\s*(INR\s*[\d,.]+)\s*\|\s*Closing Balance:\s*(INR\s*[\d,.]+)"
)


class SahyadriBankParser(DocumentParser):
    name = "sahyadri_bank_table"
    version = "1.0"

    def can_parse(self, doc: ExtractedDocument) -> bool:
        if not doc.pages:
            return False
        text = doc.pages[0].text.lower()
        return "account statement" in text and "opening balance" in text

    def extract(self, doc: ExtractedDocument) -> list[ParsedRecord]:
        page1_text = doc.pages[0].text
        inst = page1_text.splitlines()[0].split("-")[0].strip()
        if "Demo Bank" not in inst:
            for line in page1_text.splitlines():
                if "Account Statement" in line:
                    inst = line.split("-")[0].strip()
                    break

        hm = HOLDER_RE.search(page1_text)
        holder = hm.group(1).strip() if hm else ""
        masked = hm.group(2).strip() if hm else ""
        as_of = hm.group(3).strip() if hm else ""

        om = OPEN_CLOSE_RE.search(page1_text)
        opening_raw = om.group(1).strip() if om else ""
        closing_raw = om.group(2).strip() if om else ""
        opening_paise = parse_inr_to_paise(opening_raw)
        closing_paise = parse_inr_to_paise(closing_raw)

        entity_key = make_entity_key(inst, "bank", masked) if inst and masked else None

        records: list[ParsedRecord] = [
            ParsedRecord(
                record_type="bank_account",
                entity_key=entity_key,
                member_name=holder or None,
                fields=[
                    ParsedField("holder_name", holder, holder, "text", 1),
                    ParsedField("institution", inst, inst, "text", 1),
                    ParsedField("masked_number", masked, masked, "text", 1),
                    ParsedField("as_of_date", as_of, as_of, "date", 1),
                    ParsedField(
                        "opening_balance_paise",
                        opening_raw,
                        str(opening_paise) if opening_paise is not None else None,
                        "paise",
                        1,
                    ),
                    ParsedField(
                        "closing_balance_paise",
                        closing_raw,
                        str(closing_paise) if closing_paise is not None else None,
                        "paise",
                        1,
                    ),
                ],
            )
        ]

        # Extract transaction rows across every page using column x-coordinates (points).
        for page in doc.pages:
            for words in page.lines(y_tolerance=3.0):
                non_wm = [w for w in words if w.text != "SYNTHETIC"]
                if not non_wm or not DATE_RE.match(non_wm[0].text):
                    continue
                date_w = non_wm[0]
                desc_ws = [w for w in non_wm[1:] if w.x0 < 305.0]
                debit_ws = [w for w in non_wm if 305.0 <= w.x1 <= 382.0 and w.x0 >= 300.0]
                credit_ws = [w for w in non_wm if 382.0 < w.x1 <= 460.0 and w.x0 >= 378.0]
                bal_ws = [w for w in non_wm if w.x1 > 460.0 and w.x0 >= 455.0]

                desc_raw = line_text(desc_ws).strip()
                debit_raw = line_text(debit_ws).strip()
                credit_raw = line_text(credit_ws).strip()
                bal_raw = line_text(bal_ws).strip()
                row_bbox = union_bbox(non_wm)

                debit_val = parse_inr_to_paise(debit_raw)
                credit_val = parse_inr_to_paise(credit_raw)
                bal_val = parse_inr_to_paise(bal_raw)

                records.append(
                    ParsedRecord(
                        record_type="bank_txn",
                        entity_key=entity_key,
                        member_name=holder or None,
                        fields=[
                            ParsedField(
                                "txn_date", date_w.text, date_w.text, "date", page.page_no, row_bbox
                            ),
                            ParsedField(
                                "description", desc_raw, desc_raw, "text", page.page_no, row_bbox
                            ),
                            ParsedField(
                                "debit_paise",
                                debit_raw,
                                str(debit_val) if debit_val is not None else "0",
                                "paise",
                                page.page_no,
                                union_bbox(debit_ws) or row_bbox,
                            ),
                            ParsedField(
                                "credit_paise",
                                credit_raw,
                                str(credit_val) if credit_val is not None else "0",
                                "paise",
                                page.page_no,
                                union_bbox(credit_ws) or row_bbox,
                            ),
                            ParsedField(
                                "balance_paise",
                                bal_raw,
                                str(bal_val) if bal_val is not None else None,
                                "paise",
                                page.page_no,
                                union_bbox(bal_ws) or row_bbox,
                            ),
                        ],
                    )
                )

        return records
