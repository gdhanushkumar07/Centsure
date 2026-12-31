from datetime import date
from decimal import Decimal

import pytest

from app.engine.holdings import (
    FixedDeposit,
    Holding,
    allocation,
    annual_interest,
    interest_in_tax_year,
    total_assets,
)
from app.engine.money import MissingInput, UnsupportedScenario


def _mehta_holdings() -> list[Holding]:
    as_of = date(2026, 11, 30)
    return [
        Holding("fd1", "fd", 50_000_000, as_of, "doc_fd1"),
        Holding("fd2", "fd", 80_000_000, as_of, "doc_fd2"),
        Holding("fd3", "fd", 120_000_000, as_of, "doc_fd3"),
        Holding("mf_arjun", "mf", 184_000_000, as_of, "doc_mf"),
        Holding("mf_priya", "mf", 96_000_000, as_of, "doc_mf"),
        Holding("bank_arjun", "bank", 32_500_000, as_of, "doc_bank_a"),
        Holding("bank_priya", "bank", 17_500_000, as_of, "doc_bank_p"),
    ]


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


def test_total_assets_and_allocation_match_plan():
    holdings = _mehta_holdings()
    tot = total_assets(holdings, as_of=date(2026, 11, 30))
    assert tot.value == 580_000_000
    assert tot.warnings == ()

    alloc = allocation(holdings)
    assert isinstance(alloc.value, dict)
    buckets = alloc.value["buckets"]
    assert buckets["fd"]["amount_paise"] == 250_000_000
    assert buckets["fd"]["percent"] == "43.10"
    assert buckets["mf"]["amount_paise"] == 280_000_000
    assert buckets["mf"]["percent"] == "48.28"
    assert buckets["bank"]["amount_paise"] == 50_000_000
    assert buckets["bank"]["percent"] == "8.62"
    pct_sum = sum(Decimal(buckets[k]["percent"]) for k in ("fd", "mf", "bank"))
    assert pct_sum == Decimal("100.00")


def test_allocation_sums_to_100_on_repeating_thirds():
    as_of = date(2026, 11, 30)
    thirds = [
        Holding("a", "fd", 100, as_of),
        Holding("b", "mf", 100, as_of),
        Holding("c", "bank", 100, as_of),
    ]
    alloc = allocation(thirds)
    buckets = alloc.value["buckets"]  # type: ignore[index]
    assert sum(Decimal(buckets[k]["percent"]) for k in ("fd", "mf", "bank")) == Decimal("100.00")


def test_total_assets_warns_on_mismatched_as_of_and_rejects_empty_allocation():
    holdings = [Holding("h1", "bank", 10_000, date(2026, 10, 31))]
    res = total_assets(holdings, as_of=date(2026, 11, 30))
    assert len(res.warnings) == 1
    with pytest.raises(MissingInput):
        allocation([])


def test_annual_interest_and_tax_year_apportionment():
    fd = _arjun_fd()
    ann = annual_interest(fd)
    assert ann.value == 3_550_000  # ₹35,500

    # Moving on 1 Jan 2027 leaves 1 quarter (31 Mar 2027) -> ₹8,875 (matches S06).
    q_res = interest_in_tax_year(fd, date(2027, 1, 1), date(2027, 3, 31), mode="payout_quarters")
    assert q_res.value == 887_500
    assert q_res.metadata["quarters"] == 1

    # Full tax year 2026-27 has all 4 quarter-end dates -> ₹35,500.
    full_res = interest_in_tax_year(fd, date(2026, 4, 1), date(2027, 3, 31), mode="payout_quarters")
    assert full_res.value == 3_550_000
    assert full_res.metadata["quarters"] == 4

    # Explicit day-count mode (90/365 days) for comparison.
    d_res = interest_in_tax_year(fd, date(2027, 1, 1), date(2027, 3, 31), mode="act_365")
    assert d_res.metadata["days"] == 90
    assert d_res.value == 875_342  # ₹8,753.42


def test_cumulative_fd_is_unsupported():
    cum_fd = FixedDeposit(
        fd_id="fd_cum",
        principal_paise=10_000_000,
        rate_bps=700,
        payout="cumulative",
        start_date=date(2026, 4, 1),
        maturity_date=date(2027, 4, 1),
    )
    with pytest.raises(UnsupportedScenario):
        annual_interest(cum_fd)
    with pytest.raises(UnsupportedScenario):
        interest_in_tax_year(cum_fd, date(2026, 4, 1), date(2027, 3, 31))
