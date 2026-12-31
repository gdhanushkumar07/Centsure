from pathlib import Path

from app.ingestion.extract import extract_pdf
from app.ingestion.parsers.investment_summary import InvestmentSummaryParser
from app.ingestion.parsers.registry import select_parser
from app.ingestion.parsers.salary_summary import SalarySummaryParser

PDF_DIR = Path(__file__).resolve().parents[2] / "data" / "pdfs"


def _fmap(rec) -> dict[str, object]:
    return {f.name: f for f in rec.fields}


def test_investment_summary_parser_extracts_fd1_contradiction():
    doc = extract_pdf(PDF_DIR / "investment_summary.pdf")
    parser = select_parser(doc)
    assert isinstance(parser, InvestmentSummaryParser)

    recs = parser.extract(doc)
    fd_recs = [r for r in recs if r.record_type == "summary_fd"]
    assert len(fd_recs) == 3

    fd1 = next(r for r in fd_recs if r.entity_key == "sahyadri_demo_bank:fd:xxxx_4410")
    assert _fmap(fd1)["principal_paise"].normalized_value == "55000000"  # ₹5,50,000 contradiction
    assert _fmap(fd1)["principal_paise"].bbox is not None


def test_salary_summary_parser_extracts_arjun_salary():
    doc = extract_pdf(PDF_DIR / "form16_like_arjun.pdf")
    parser = select_parser(doc)
    assert isinstance(parser, SalarySummaryParser)

    recs = parser.extract(doc)
    assert len(recs) == 1
    fmap = _fmap(recs[0])
    assert fmap["tax_year"].normalized_value == "2026-27"
    assert fmap["regime"].normalized_value == "new"
    assert fmap["salary_gross_paise"].normalized_value == "210000000"
    assert fmap["special_rate_income"].normalized_value == "0"


def test_malicious_note_has_no_structured_parser():
    doc = extract_pdf(PDF_DIR / "malicious_note.pdf")
    assert select_parser(doc) is None
