from pathlib import Path

from app.ingestion.extract import extract_pdf
from app.ingestion.parsers.bank_sahyadri import SahyadriBankParser
from app.ingestion.parsers.mf_statement import MFStatementParser

PDF_DIR = Path(__file__).resolve().parents[2] / "data" / "pdfs"


def _fmap(rec) -> dict[str, object]:
    return {f.name: f for f in rec.fields}


def test_bank_parser_arjun_and_priya_running_balances():
    parser = SahyadriBankParser()
    for filename, expected_closing, expected_member in [
        ("bank_arjun.pdf", 32_500_000, "Arjun Mehta"),
        ("bank_priya.pdf", 17_500_000, "Priya Mehta"),
    ]:
        doc = extract_pdf(PDF_DIR / filename)
        assert parser.can_parse(doc) is True
        recs = parser.extract(doc)
        acct = next(r for r in recs if r.record_type == "bank_account")
        txns = [r for r in recs if r.record_type == "bank_txn"]
        assert acct.member_name == expected_member
        assert len(txns) >= 20

        amap = _fmap(acct)
        opening = int(amap["opening_balance_paise"].normalized_value)
        closing = int(amap["closing_balance_paise"].normalized_value)
        assert closing == expected_closing

        running = opening
        for txn in txns:
            tmap = _fmap(txn)
            debit = int(tmap["debit_paise"].normalized_value)
            credit = int(tmap["credit_paise"].normalized_value)
            bal = int(tmap["balance_paise"].normalized_value)
            running = running - debit + credit
            assert bal == running
            assert tmap["txn_date"].bbox is not None
        assert running == closing


def test_mf_parser_extracts_rows_and_printed_total():
    parser = MFStatementParser()
    doc = extract_pdf(PDF_DIR / "mf_statement.pdf")
    assert parser.can_parse(doc) is True

    recs = parser.extract(doc)
    holdings = [r for r in recs if r.record_type == "mf_holding"]
    totals = [r for r in recs if r.record_type == "mf_total"]
    assert len(holdings) == 4
    assert len(totals) == 1

    printed = int(_fmap(totals[0])["printed_total_paise"].normalized_value)
    assert printed == 280_000_000
    computed = sum(int(_fmap(h)["market_value_paise"].normalized_value) for h in holdings)
    assert computed == printed
