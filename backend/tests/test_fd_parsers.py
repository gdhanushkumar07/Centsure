from pathlib import Path

from app.ingestion.extract import extract_pdf
from app.ingestion.parsers.deccan_fd import DeccanFDParser
from app.ingestion.parsers.sahyadri_fd import SahyadriFDParser

PDF_DIR = Path(__file__).resolve().parents[2] / "data" / "pdfs"


def _field_map(record) -> dict[str, object]:
    return {f.name: f for f in record.fields}


def test_sahyadri_fd_parser_extracts_arjun_and_bad_rate():
    parser = SahyadriFDParser()
    doc = extract_pdf(PDF_DIR / "fd_sahyadri_arjun.pdf")
    assert parser.can_parse(doc) is True
    assert DeccanFDParser().can_parse(doc) is False

    recs = parser.extract(doc)
    assert len(recs) == 1
    rec = recs[0]
    assert rec.record_type == "fd"
    assert rec.member_name == "Arjun Mehta"
    assert rec.entity_key == "sahyadri_demo_bank:fd:xxxx_4410"

    fmap = _field_map(rec)
    assert fmap["principal_paise"].normalized_value == "50000000"
    assert fmap["rate_bps"].normalized_value == "710"
    assert fmap["premature_penalty_bps"].normalized_value == "100"
    assert fmap["held_period_rate_bps"].normalized_value is None
    assert fmap["principal_paise"].page_no == 1
    assert fmap["principal_paise"].bbox is not None

    # Bad-rate FD extracts 7100 bps (71.00%) faithfully so validators flag it.
    bad_doc = extract_pdf(PDF_DIR / "fd_bad_rate.pdf")
    assert parser.can_parse(bad_doc) is True
    bad_fmap = _field_map(parser.extract(bad_doc)[0])
    assert bad_fmap["rate_bps"].normalized_value == "7100"


def test_deccan_fd_parser_extracts_kamala_alt_layout():
    parser = DeccanFDParser()
    doc = extract_pdf(PDF_DIR / "fd_deccan_kamala.pdf")
    assert parser.can_parse(doc) is True
    assert SahyadriFDParser().can_parse(doc) is False

    recs = parser.extract(doc)
    assert len(recs) == 1
    rec = recs[0]
    assert rec.member_name == "Kamala Mehta"
    assert rec.entity_key == "deccan_demo_bank:fd:xxxx_7731"

    fmap = _field_map(rec)
    assert fmap["principal_paise"].normalized_value == "120000000"
    assert fmap["rate_bps"].normalized_value == "760"
    assert fmap["payout"].normalized_value == "quarterly"
    assert fmap["maturity_date"].normalized_value == "2028-04-01"
    assert fmap["principal_paise"].bbox is not None
