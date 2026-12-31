from pathlib import Path

import pytest

from app.engine.money import MissingInput, UnsupportedScenario
from app.engine.rules import UnverifiedRuleError, load_rules
from app.engine.tax import (
    TaxProfile,
    income_tax,
    incremental_tax,
    taxable_income_from_profile,
)

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROD_RULES = BACKEND_ROOT / "rules" / "in" / "ty2026_27.yaml"
FIXTURE_RULES = BACKEND_ROOT / "tests" / "fixtures" / "ty2026_27_test_fixture.yaml"


def _fixture_rules():
    return load_rules(FIXTURE_RULES, allow_test_fixture=True)


def _arjun_profile() -> TaxProfile:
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
        source_id="form16_like_arjun.pdf#p1",
    )


def _kamala_profile() -> TaxProfile:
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


def test_four_plan_unit_cases_new_regime():
    rules = _fixture_rules()
    arjun = _arjun_profile()

    # Case 1: ₹12,00,000 -> ₹0 (rebate)
    t1 = income_tax(arjun, 120_000_000, rules)
    assert t1.total_tax_paise == 0
    assert t1.rebate_paise == 6_000_000

    # Case 2: ₹12,10,000 -> ₹10,400 (marginal relief)
    t2 = income_tax(arjun, 121_000_000, rules)
    assert t2.slab_tax_paise == 6_150_000
    assert t2.marginal_relief_paise == 5_150_000
    assert t2.tax_after_rebate_paise == 1_000_000
    assert t2.cess_paise == 40_000
    assert t2.total_tax_paise == 1_040_000

    # Case 3: ₹20,25,000 -> ₹2,14,500 (slabs)
    t3 = income_tax(arjun, 202_500_000, rules)
    assert t3.total_tax_paise == 21_450_000

    # Case 4: ₹20,60,500 -> ₹2,23,730 (slabs; diff ₹9,230)
    t4 = income_tax(arjun, 206_050_000, rules)
    assert t4.total_tax_paise == 22_373_000
    assert t4.total_tax_paise - t3.total_tax_paise == 923_000


def test_incremental_tax_matches_arjun_and_kamala_worked_example():
    rules = _fixture_rules()
    arjun = _arjun_profile()
    kamala = _kamala_profile()

    arjun_base = int(taxable_income_from_profile(arjun, 0, rules).value)  # type: ignore[arg-type]
    assert arjun_base == 202_500_000  # ₹20,25,000

    kamala_base = int(taxable_income_from_profile(kamala, 0, rules).value)  # type: ignore[arg-type]
    assert kamala_base == 41_620_000  # ₹4,00,000 - ₹75,000 + ₹91,200 = ₹4,16,200
    kamala_with = int(taxable_income_from_profile(kamala, 3_550_000, rules).value)  # type: ignore[arg-type]
    assert kamala_with == 45_170_000  # ₹4,51,700

    arjun_inc = incremental_tax(arjun, arjun_base, 3_550_000, rules)
    kamala_inc = incremental_tax(kamala, kamala_base, 3_550_000, rules)
    assert arjun_inc.value == 923_000  # ₹9,230
    assert kamala_inc.value == 0


def test_incremental_tax_near_rebate_threshold_is_not_flat_slab():
    rules = _fixture_rules()
    prof = _arjun_profile()
    # Adding ₹10,000 above ₹12,00,000 costs ₹10,400 (104%), NOT slab rate 15%.
    inc = incremental_tax(prof, 120_000_000, 1_000_000, rules)
    assert inc.value == 1_040_000


def test_engine_refuses_unverified_production_rules():
    prod = load_rules(PROD_RULES)
    with pytest.raises(UnverifiedRuleError):
        income_tax(_arjun_profile(), 120_000_000, prod)


def test_engine_scope_abstentions_and_missing_inputs():
    rules = _fixture_rules()
    with pytest.raises(UnsupportedScenario):
        income_tax(TaxProfile("m", "2026-27", "new", 30, False), 100_000_000, rules)
    with pytest.raises(UnsupportedScenario):
        income_tax(TaxProfile("m", "2025-26", "new", 30, True), 100_000_000, rules)
    with pytest.raises(UnsupportedScenario):
        income_tax(
            TaxProfile("m", "2026-27", "new", 30, True, has_special_rate_income=True),
            100_000_000,
            rules,
        )
    with pytest.raises(UnsupportedScenario):
        income_tax(
            TaxProfile("m", "2026-27", "new", 30, True, entity_type="huf"),
            100_000_000,
            rules,
        )
    with pytest.raises(MissingInput):
        income_tax(TaxProfile("m", "2026-27", None, 30, True), 100_000_000, rules)
    with pytest.raises(MissingInput):
        income_tax(TaxProfile("m", "2026-27", "new", 30, None), 100_000_000, rules)


def test_old_regime_age_slabs_rebate_and_deposit_deduction():
    rules = _fixture_rules()
    # Missing age raises MissingInput under old regime.
    with pytest.raises(MissingInput, match="age_years"):
        income_tax(TaxProfile("m", "2026-27", "old", None, True), 60_000_000, rules)

    # Same ₹6,00,000 taxable income across age brackets (fixture slabs):
    # below 60: 2.5L-5L @5% (12,500) + 5L-6L @20% (20,000) = 32,500; +4% cess = 33,800
    t_young = income_tax(TaxProfile("y", "2026-27", "old", 35, True), 60_000_000, rules)
    assert t_young.total_tax_paise == 3_380_000

    # senior 60-79: 3L-5L @5% (10,000) + 5L-6L @20% (20,000) = 30,000; +4% cess = 31,200
    t_senior = income_tax(TaxProfile("s", "2026-27", "old", 68, True), 60_000_000, rules)
    assert t_senior.total_tax_paise == 3_120_000

    # super-senior 80+: 5L-6L @20% (20,000); +4% cess = 20,800
    t_super = income_tax(TaxProfile("u", "2026-27", "old", 82, True), 60_000_000, rules)
    assert t_super.total_tax_paise == 2_080_000

    # Old-regime rebate at ₹5,00,000 -> ₹0.
    t_rebate = income_tax(TaxProfile("r", "2026-27", "old", 35, True), 50_000_000, rules)
    assert t_rebate.total_tax_paise == 0
    assert t_rebate.rebate_paise == 1_250_000

    # Deposit interest deduction caps differ for senior (₹50,000) vs non-senior (₹10,000).
    sen_prof = TaxProfile(
        "s",
        "2026-27",
        "old",
        68,
        True,
        pension_gross_paise=40_000_000,
        other_interest_paise=6_000_000,
    )
    sen_inc = taxable_income_from_profile(sen_prof, 0, rules)
    # 4,00,000 - 50,000 (std) + 60,000 - 50,000 (dep deduction) = 3,60,000
    assert sen_inc.value == 36_000_000
    assert "deposit_interest_deduction" in sen_inc.rule_ids

    yng_prof = TaxProfile(
        "y",
        "2026-27",
        "old",
        35,
        True,
        salary_gross_paise=40_000_000,
        other_interest_paise=6_000_000,
    )
    yng_inc = taxable_income_from_profile(yng_prof, 0, rules)
    # 4,00,000 - 50,000 (std) + 60,000 - 10,000 (dep deduction) = 4,00,000
    assert yng_inc.value == 40_000_000


def test_surcharge_and_marginal_relief():
    rules = _fixture_rules()
    prof = _arjun_profile()

    # Exactly ₹50,00,000 -> no surcharge.
    at_50l = income_tax(prof, 500_000_000, rules)
    assert at_50l.surcharge_paise == 0
    assert "surcharge" not in at_50l.rule_ids

    # ₹50,10,000 -> marginal relief caps (tax + surcharge) at tax(50L) + ₹10,000.
    just_over = income_tax(prof, 501_000_000, rules)
    assert "surcharge" in just_over.rule_ids
    assert just_over.tax_after_rebate_paise + just_over.surcharge_paise == (
        at_50l.tax_after_rebate_paise + 1_000_000
    )

    # ₹60,00,000 -> full 10% surcharge applies cleanly without marginal relief.
    at_60l = income_tax(prof, 600_000_000, rules)
    expected_surcharge = at_60l.tax_after_rebate_paise // 10
    assert at_60l.surcharge_paise == expected_surcharge

    # Second threshold (₹1,00,00,000 -> ₹1,00,10,000): recursive marginal relief holds.
    at_1cr = income_tax(prof, 1_000_000_000, rules)
    over_1cr = income_tax(prof, 1_001_000_000, rules)
    assert over_1cr.tax_after_rebate_paise + over_1cr.surcharge_paise == (
        at_1cr.tax_after_rebate_paise + at_1cr.surcharge_paise + 1_000_000
    )

    # Exceeds fixture max_supported_income_rupees (₹5 cr) -> abstains.
    with pytest.raises(UnsupportedScenario):
        income_tax(prof, 6_000_000_000, rules)
