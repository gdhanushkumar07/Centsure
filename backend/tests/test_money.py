from decimal import Decimal

import pytest

from app.engine.money import (
    MissingInput,
    UnsupportedScenario,
    bps_to_rate,
    format_bps,
    format_indian_number,
    format_inr,
    money_payload,
    paise_to_rupees,
    pct_of_paise,
    round_tax_to_nearest_rupees,
    rupees_to_paise,
)


def test_rupees_and_paise_conversions_reject_floats():
    assert rupees_to_paise(500000) == 50_000_000
    assert rupees_to_paise("2307.50") == 230_750
    assert rupees_to_paise(Decimal("9230")) == 923_000
    assert paise_to_rupees(230_750) == Decimal("2307.50")
    assert bps_to_rate(710) == Decimal("0.071")
    with pytest.raises(TypeError):
        rupees_to_paise(12.34)  # type: ignore[arg-type]


def test_indian_formatting_and_money_payload():
    assert format_indian_number(0) == "0"
    assert format_indian_number(999) == "999"
    assert format_indian_number(1000) == "1,000"
    assert format_indian_number(500000) == "5,00,000"
    assert format_indian_number(5800000) == "58,00,000"
    assert format_inr(923_000) == "₹9,230"
    assert format_inr(230_750) == "₹2,307.50"
    assert format_inr(923_000, show_zero_paise=True) == "₹9,230.00"
    assert format_inr(-50_000) == "-₹500"
    assert money_payload(923_000) == {"paise": 923_000, "display": "₹9,230"}
    assert format_bps(710) == "7.10%"
    assert format_bps(100) == "1.00%"


def test_pct_and_tax_rounding():
    # ₹5,00,000 * 7.10% = ₹35,500
    assert pct_of_paise(50_000_000, 710) == 3_550_000
    # Rounding disabled (exact paise)
    assert round_tax_to_nearest_rupees(230_750, None) == 230_750
    # Statutory nearest-10 rounding
    assert round_tax_to_nearest_rupees(230_499, 10) == 230_000
    assert round_tax_to_nearest_rupees(230_500, 10) == 231_000


def test_missing_input_and_unsupported_exceptions():
    mi = MissingInput("held_period_rate", "Needed for premature withdrawal net benefit.")
    assert mi.field == "held_period_rate"
    assert "held_period_rate" in str(mi)

    us = UnsupportedScenario("Capital gains excluded in MVP.")
    assert us.code == "UNSUPPORTED"
