from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
FAMILIES_PATH = REPO_ROOT / "data" / "families.yaml"


def _load_data() -> dict:
    return yaml.safe_load(FAMILIES_PATH.read_text(encoding="utf-8"))


def _get_family(data: dict, family_id: str) -> dict:
    for fam in data["families"]:
        if fam["id"] == family_id:
            return fam
    raise AssertionError(f"Family {family_id} not found")


def test_mehta_totals_match_plan():
    data = _load_data()
    assert data["meta"]["synthetic_only"] is True
    mehta = _get_family(data, "fam_mehta")

    fd_total = sum(fd["principal_paise"] for fd in mehta["fixed_deposits"])
    mf_total = sum(mf["market_value_paise"] for mf in mehta["mf_holdings"])
    bank_total = sum(acct["closing_balance_paise"] for acct in mehta["bank_accounts"])
    grand_total = fd_total + mf_total + bank_total

    expected = mehta["expected_totals"]
    assert fd_total == expected["fd_total_paise"] == 250_000_000
    assert mf_total == expected["mf_total_paise"] == 280_000_000
    assert bank_total == expected["bank_total_paise"] == 50_000_000
    assert grand_total == expected["grand_total_paise"] == 580_000_000

    # Percentages rounded to 2 decimal places sum to 100.00%
    def pct(part: int) -> Decimal:
        return (Decimal(part) * Decimal(100) / Decimal(grand_total)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    assert str(pct(fd_total)) == expected["fd_allocation_pct"] == "43.10"
    assert str(pct(mf_total)) == expected["mf_allocation_pct"] == "48.28"
    assert str(pct(bank_total)) == expected["bank_allocation_pct"] == "8.62"
    assert pct(fd_total) + pct(mf_total) + pct(bank_total) == Decimal("100.00")


def test_mehta_annual_fd_interest_matches_plan():
    data = _load_data()
    mehta = _get_family(data, "fam_mehta")

    total_interest = 0
    per_fd = {}
    for fd in mehta["fixed_deposits"]:
        annual = (Decimal(fd["principal_paise"]) * Decimal(fd["rate_bps"])) / Decimal(10_000)
        assert annual == int(annual)
        per_fd[fd["id"]] = int(annual)
        total_interest += int(annual)

    assert per_fd["fd_arjun_sahyadri"] == 3_550_000   # ₹35,500
    assert per_fd["fd_priya_sahyadri"] == 5_520_000   # ₹55,200
    assert per_fd["fd_kamala_deccan"] == 9_120_000    # ₹91,200
    assert total_interest == mehta["expected_totals"]["annual_fd_interest_paise"] == 18_190_000


def test_mf_holdings_units_times_nav_exact():
    data = _load_data()
    mehta = _get_family(data, "fam_mehta")
    by_member: dict[str, int] = {}

    for mf in mehta["mf_holdings"]:
        computed = Decimal(mf["units"]) * Decimal(mf["nav_paise"])
        assert computed == Decimal(mf["market_value_paise"])
        by_member[mf["member_id"]] = by_member.get(mf["member_id"], 0) + mf["market_value_paise"]

    assert by_member["mem_arjun"] == 184_000_000   # ₹18,40,000
    assert by_member["mem_priya"] == 96_000_000    # ₹9,60,000


def test_arjun_fd_missing_held_period_rate_and_iyer_isolation():
    data = _load_data()
    mehta = _get_family(data, "fam_mehta")
    arjun_fd = next(fd for fd in mehta["fixed_deposits"] if fd["id"] == "fd_arjun_sahyadri")
    assert arjun_fd["premature_penalty_bps"] == 100
    assert arjun_fd["held_period_rate_bps"] is None

    iyer = _get_family(data, "fam_iyer")
    mehta_members = {m["id"] for m in mehta["members"]}
    iyer_members = {m["id"] for m in iyer["members"]}
    assert mehta_members.isdisjoint(iyer_members)
    assert len(iyer["fixed_deposits"]) == 1
