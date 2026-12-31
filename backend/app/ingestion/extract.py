"""PyMuPDF text and word-bounding-box extraction."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf


@dataclass(frozen=True)
class WordBox:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    block_no: int
    line_no: int
    word_no: int


@dataclass(frozen=True)
class ExtractedPage:
    page_no: int
    width: float
    height: float
    text: str
    words: tuple[WordBox, ...]

    def lines(self, y_tolerance: float = 3.0) -> list[list[WordBox]]:
        """Group words into visual horizontal lines ordered top-to-bottom, left-to-right."""
        if not self.words:
            return []
        ordered = sorted(self.words, key=lambda w: (round(w.y0, 1), w.x0))
        grouped: list[list[WordBox]] = []
        for word in ordered:
            if grouped and abs(word.y0 - grouped[-1][0].y0) <= y_tolerance:
                grouped[-1].append(word)
            else:
                grouped.append([word])
        for line in grouped:
            line.sort(key=lambda w: w.x0)
        return grouped


@dataclass(frozen=True)
class ExtractedDocument:
    pages: tuple[ExtractedPage, ...]

    @property
    def full_text(self) -> str:
        return "\n".join(p.text for p in self.pages)

    @property
    def has_text_layer(self) -> bool:
        return any(len(p.words) > 0 for p in self.pages)


def extract_pdf(pdf_path: Path) -> ExtractedDocument:
    doc = pymupdf.open(str(pdf_path))
    try:
        pages: list[ExtractedPage] = []
        for idx, page in enumerate(doc, start=1):
            rect = page.rect
            raw_words = page.get_text("words")
            words = tuple(
                WordBox(
                    x0=float(w[0]),
                    y0=float(w[1]),
                    x1=float(w[2]),
                    y1=float(w[3]),
                    text=str(w[4]),
                    block_no=int(w[5]),
                    line_no=int(w[6]),
                    word_no=int(w[7]),
                )
                for w in raw_words
            )
            pages.append(
                ExtractedPage(
                    page_no=idx,
                    width=float(rect.width),
                    height=float(rect.height),
                    text=page.get_text("text"),
                    words=words,
                )
            )
        return ExtractedDocument(pages=tuple(pages))
    finally:
        doc.close()
