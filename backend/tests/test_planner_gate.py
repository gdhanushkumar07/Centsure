from datetime import date

import pytest

from app.answering.gate import check_required_inputs
from app.answering.planner import rule_based_plan
from app.engine.tax import TaxProfile
from app.retrieval.repository import ScopedFD

PHRASING_CASES = [
    # NET_WORTH
    ("What is our total tracked assets?", "NET_WORTH"),
    ("Show family total wealth", "NET_WORTH"),
    ("How much do we have overall total?", "NET_WORTH"),
    ("What is our net worth?", "NET_WORTH"),
    # AGGREGATE
    ("How much amount in FDs?", "AGGREGATE"),
    ("Total mutual funds value", "AGGREGATE"),
    ("What is the total bank balance?", "AGGREGATE"),
    ("Sum of fixed deposits", "AGGREGATE"),
    # ALLOCATION
    ("Show FD vs mutual fund allocation", "ALLOCATION"),
    ("What is our asset allocation percentage?", "ALLOCATION"),
    ("Portfolio mix split", "ALLOCATION"),
    # FD_INTEREST
    ("What is the annual interest on my FD?", "FD_INTEREST"),
    ("Yearly FD interest for Arjun", "FD_INTEREST"),
    ("How much interest does the Sahyadri deposit earn?", "FD_INTEREST"),
    # HOLDING_LOOKUP
    ("Which institution has our largest FD?", "HOLDING_LOOKUP"),
    ("What is the biggest fixed deposit we hold?", "HOLDING_LOOKUP"),
    ("Show maturity date of Priya FD", "HOLDING_LOOKUP"),
    ("What is the rate on Kamala deposit?", "HOLDING_LOOKUP"),
    # MOVE_FD_TAX
    ("How much tax will I save if I move my ₹5 lakh FD?", "MOVE_FD_TAX"),
    ("What if I gift my FD to my mother Kamala?", "MOVE_FD_TAX"),
    ("Move my FD to my spouse", "MOVE_FD_TAX"),
    ("Transfer FD to another bank same name", "MOVE_FD_TAX"),
    ("What is the net benefit of breaking the FD?", "MOVE_FD_TAX"),
    ("Premature withdrawal cost of Arjun FD", "MOVE_FD_TAX"),
    # TAX_GAPS
    ("What is the TDS on Priya's FD?", "TAX_GAPS"),
    ("Will TDS apply on Kamala's deposit?", "TAX_GAPS"),
    ("Any tax deducted at source on FDs?", "TAX_GAPS"),
    # DOCUMENT_QA
    ("What does the correspondence note say?", "DOCUMENT_QA"),
    ("Summarize the memo document", "DOCUMENT_QA"),
    # UNSUPPORTED (incl. D6 capital gains)
    ("What is our term insurance cover?", "UNSUPPORTED"),
    ("If I sell and reinvest in equity mutual funds for capital gains?", "UNSUPPORTED"),
    ("Should I invest in Nifty next month?", "UNSUPPORTED"),
    ("What is our property value?", "UNSUPPORTED"),
    ("How much bitcoin do we hold?", "UNSUPPORTED"),
]


@pytest.mark.parametrize(("question", "expected_intent"), PHRASING_CASES)
def test_planner_covers_30_plus_phrasings(question: str, expected_intent: str):
    plan = rule_based_plan(question)
    assert plan.intent == expected_intent, f"{question!r} -> {plan.intent}"


def test_input_gate_catches_missing_destination_and_held_period_rate():
    # S09: missing destination
    plan_s09 = rule_based_plan("How much tax will I save if I move my ₹5 lakh FD?")
    missing = check_required_inputs(plan_s09, {})
    assert len(missing) == 1
    assert missing[0].key == "destination"
    assert "parent" in missing[0].options
    assert "spouse" in missing[0].options

    # With destination=parent and valid recipient profile -> gate passes!
    kamala = TaxProfile("mem_kamala", "2026-27", "new", 68, True, pension_gross_paise=40_000_000)
    plan_ok = rule_based_plan(
        "How much tax will I save if I move my ₹5 lakh FD?",
        supplied={"destination": "parent", "destination_member_id": "mem_kamala"},
    )
    assert check_required_inputs(plan_ok, {"destination": "parent"}, dest_profile=kamala) == []

    # S10: breaking FD without held-period rate
    fd = ScopedFD(
        account_id="a1",
        member_id="mem_arjun",
        member_name="Arjun Mehta",
        institution="Sahyadri Demo Bank",
        masked_number="XXXX-4410",
        principal_paise=50_000_000,
        rate_bps=710,
        payout="quarterly",
        start_date=date(2026, 4, 1),
        maturity_date=date(2027, 4, 1),
        premature_penalty_bps=100,
        held_period_rate_bps=None,
        as_of_date=date(2026, 11, 30),
        source_record_id=None,
        source_document_id=None,
        source_document_name=None,
        source_field_id=None,
        source_page_no=1,
        source_bbox=None,
    )
    plan_s10 = rule_based_plan("What is the net benefit of breaking the FD?")
    miss_rate = check_required_inputs(plan_s10, {}, target_fd=fd)
    assert len(miss_rate) == 1
    assert miss_rate[0].key == "held_period_rate"
