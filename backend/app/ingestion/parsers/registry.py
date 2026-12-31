"""Parser registry dispatching documents to the matching layout parser."""

from __future__ import annotations

from app.ingestion.extract import ExtractedDocument
from app.ingestion.parsers.bank_sahyadri import SahyadriBankParser
from app.ingestion.parsers.base import DocumentParser
from app.ingestion.parsers.deccan_fd import DeccanFDParser
from app.ingestion.parsers.investment_summary import InvestmentSummaryParser
from app.ingestion.parsers.mf_statement import MFStatementParser
from app.ingestion.parsers.sahyadri_fd import SahyadriFDParser
from app.ingestion.parsers.salary_summary import SalarySummaryParser

PARSERS: tuple[DocumentParser, ...] = (
    SahyadriFDParser(),
    DeccanFDParser(),
    SahyadriBankParser(),
    MFStatementParser(),
    InvestmentSummaryParser(),
    SalarySummaryParser(),
)


def select_parser(doc: ExtractedDocument) -> DocumentParser | None:
    for parser in PARSERS:
        if parser.can_parse(doc):
            return parser
    return None
