from datetime import date
from pathlib import Path

import pytest

from app.engine.holdings import FixedDeposit
from app.engine.money import MissingInput, UnsupportedScenario
from app.engine.rules import UnverifiedRuleError, load_rules
from app.engine.scenarios import estimate_tds, move_fd_scenario, premature_cost
from app.engine.tax import TaxProfile

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROD_RULES = BACKEND_ROOT / "rules" / "in" / "ty2026_27.yaml"
FIXTURE_RULES = BACKEND_ROOT / "tests" / "fixtures" / "ty2026_27_test_fixture.yaml"


def _fixture_rules():
    return load_rules(FIXTURE_RULES, allow_test_fixture=True)


def _arjun_fd() -> FixedDeposit:
    return FixedDeposit(
        fd_id="fd_arjun_sahyadri",
        principal_paise=50_000_000,
        rate_bps=710,
        payout="quarterly",
        start_date=date(2026, 4, 1),
        maturity_date=date(2027, 4, 1),
        premature_penalty_bps=100,
        held_period_rate_bps=None,
        source_id="fd_sahyadri_arjun.pdf#p1",
    )


def _arjun() -> TaxProfile:
    return TaxProfile(
        member_id="mem_arjun",
        tax_year="2026-27",
        regime="new",
        age_years=37,
        is_resident=True,
        salary_gross_paise=210_000_000,
        pension_gross_paise=0,
        other_interest_paise=0,
        source="document",
    )


def _kamala() -> TaxProfile:
    return TaxProfile(
        member_id="mem_kamala",
        tax_year="2026-27",
        regime="new",
        age_years=68,
        is_resident=True,
        salary_gross_paise=0,
        pension_gross_paise=40_000_000,
        other_interest_paise=9_120_000,
        source="user_stated",
    )


def test_s06_move_to_parent_matches_worked_example():
    rules = _fixture_rules()
    sc = move_fd_scenario(
        _arjun_fd(),
        "parent",
        date(2027, 1, 1),
        _arjun(),
        _kamala(),
        rules,
        dest_existing_bank_interest_paise=9_120_000,
    )
    assert sc.status == "ESTIMATE"
    assert sc.annual_interest_paise == 3_550_000      # ₹35,500
    assert sc.full_year_saving_paise == 923_000        # ₹9,230
    assert sc.shifted_interest_paise == 887_500        # ₹8,875 (1/4 quarter)
    assert sc.tax_year_saving_paise == 230_750         # ₹2,307.50
    assert sc.source_full_year_tax_paise == 923_000
    assert sc.dest_full_year_tax_paise == 0
    assert any("held" in m.lower() for m in sc.missing_information)
    assert sc.tds_note is not None
    assert "₹1,26,700" in sc.tds_note                  # S17


def test_s07_s08_s09_and_capital_gains_declined():
    rules = _fixture_rules()
    fd = _arjun_fd()
    arjun = _arjun()

    # S07: spouse clubbing
    sp = move_fd_scenario(fd, "spouse", date(2027, 1, 1), arjun, None, rules)
    assert sp.full_year_saving_paise == 0
    assert "clubbing" in sp.rule_ids

    # minor_child also clubbed
    mc = move_fd_scenario(fd, "minor_child", date(2027, 1, 1), arjun, None, rules)
    assert mc.full_year_saving_paise == 0
    assert "clubbing" in mc.rule_ids

    # S08: another bank, same name
    ab = move_fd_scenario(fd, "another_bank_same_name", date(2027, 1, 1), arjun, None, rules)
    assert ab.full_year_saving_paise == 0
    assert ab.tds_note is not None

    # S09: missing destination
    with pytest.raises(MissingInput) as exc:
        move_fd_scenario(fd, None, date(2027, 1, 1), arjun, None, rules)
    assert exc.value.field == "destination"

    # D6: capital gains / reinvest declined
    with pytest.raises(UnsupportedScenario):
        move_fd_scenario(fd, "other_investment", date(2027, 1, 1), arjun, None, rules)


def test_s10_premature_cost_and_with_rate():
    fd = _arjun_fd()
    with pytest.raises(MissingInput) as exc:
        premature_cost(fd, date(2027, 1, 1))
    assert exc.value.field == "held_period_rate"

    # Held-period card rate 6.00% less 1.00% penalty -> net 5.00% vs 7.10% (2.10% gap).
    res = premature_cost(fd, date(2027, 1, 1), held_period_rate_bps=600)
    assert res.metadata["net_rate_bps"] == 500
    assert res.metadata["elapsed_days"] == 275
    assert int(res.value) > 0  # type: ignore[arg-type]


def test_s16_and_s17_tds_estimates():
    rules = _fixture_rules()
    # S16: Priya's FD2 ₹55,200 (non-senior threshold ₹50,000) -> TDS ₹5,520
    priya_tds = estimate_tds(5_520_000, is_senior=False, rules=rules)
    assert priya_tds.metadata["triggers"] is True
    assert priya_tds.value == 552_000

    # Below threshold -> ₹0
    low_tds = estimate_tds(4_000_000, is_senior=False, rules=rules)
    assert low_tds.metadata["triggers"] is False
    assert low_tds.value == 0

    # S17: Kamala's combined Deccan interest ₹1,26,700 (senior threshold ₹1,00,000) -> triggers
    kamala_tds = estimate_tds(12_670_000, is_senior=True, rules=rules)
    assert kamala_tds.metadata["triggers"] is True
    assert kamala_tds.value == 1_267_000


def test_scenarios_refuse_unverified_production_rules():
    prod = load_rules(PROD_RULES)
    with pytest.raises(UnverifiedRuleError):
        estimate_tds(5_520_000, is_senior=False, rules=prod)
    with pytest.raises(UnverifiedRuleError):
        move_fd_scenario(_arjun_fd(), "spouse", date(2027, 1, 1), _arjun(), None, prod)
