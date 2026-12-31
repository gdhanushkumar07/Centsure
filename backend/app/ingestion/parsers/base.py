"""Shared document parser interface and normalisation helpers."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from app.ingestion.extract import ExtractedDocument, ExtractedPage, WordBox

MONEY_RE = re.compile(r"^(?:INR|Rs\.?|₹)?\s*(-?[\d,]+(?:\.\d{1,2})?)$", re.IGNORECASE)
PCT_RE = re.compile(r"^(-?\d+(?:\.\d{1,4})?)\s*%$")


@dataclass(frozen=True)
class ParsedField:
    name: str
    raw_value: str
    normalized_value: str | None
    value_type: str  # paise | bps | date | text | int | decimal
    page_no: int
    bbox: tuple[float, float, float, float] | None = None

    @property
    def bbox_json(self) -> str | None:
        if self.bbox is None:
            return None
        return json.dumps([round(v, 2) for v in self.bbox])


@dataclass(frozen=True)
class ParsedRecord:
    record_type: str  # fd | mf_holding | mf_total | bank_account | bank_txn | summary_item | salary
    entity_key: str | None
    member_name: str | None
    fields: list[ParsedField] = field(default_factory=list)


class DocumentParser(ABC):
    name: str
    version: str = "1.0"

    @abstractmethod
    def can_parse(self, doc: ExtractedDocument) -> bool: ...

    @abstractmethod
    def extract(self, doc: ExtractedDocument) -> list[ParsedRecord]: ...


def union_bbox(words: list[WordBox]) -> tuple[float, float, float, float] | None:
    if not words:
        return None
    return (
        min(w.x0 for w in words),
        min(w.y0 for w in words),
        max(w.x1 for w in words),
        max(w.y1 for w in words),
    )


def line_text(words: list[WordBox]) -> str:
    return " ".join(w.text for w in words)


def parse_inr_to_paise(raw: str) -> int | None:
    cleaned = raw.strip()
    if not cleaned or cleaned == "-":
        return None
    m = MONEY_RE.match(cleaned)
    if not m:
        return None
    num = Decimal(m.group(1).replace(",", ""))
    return int((num * Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def parse_pct_to_bps(raw: str) -> int | None:
    cleaned = raw.strip()
    m = PCT_RE.match(cleaned)
    if not m:
        return None
    num = Decimal(m.group(1))
    return int((num * Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def extract_kv_pairs(
    page: ExtractedPage,
    *,
    label_x_max: float = 240.0,
) -> list[tuple[str, str, tuple[float, float, float, float] | None]]:
    """Extract (label, value, value_bbox) rows from a 2-column key-value page."""
    pairs: list[tuple[str, str, tuple[float, float, float, float] | None]] = []
    for words in page.lines(y_tolerance=3.5):
        # Skip diagonal watermark words injected across middle of page.
        non_wm = [w for w in words if w.text != "SYNTHETIC"]
        if not non_wm:
            continue
        left = [w for w in non_wm if w.x0 < label_x_max]
        right = [w for w in non_wm if w.x0 >= label_x_max]
        if left and right:
            pairs.append((line_text(left).strip(), line_text(right).strip(), union_bbox(right)))
    return pairs


def make_entity_key(institution: str, kind: str, masked_number: str) -> str:
    norm_inst = re.sub(r"[^a-z0-9]+", "_", institution.strip().lower()).strip("_")
    norm_num = re.sub(r"[^a-z0-9]+", "_", masked_number.strip().lower()).strip("_")
    return f"{norm_inst}:{kind}:{norm_num}"
