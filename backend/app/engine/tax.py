"""Pure Indian income-tax calculation engine (no DB, network, or LLM).

Every slab, rebate, deduction, cess, and surcharge parameter is fetched strictly
from RuleSet.require(), which refuses unverified rules.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from app.engine.money import (
    CalculationStep,
    MissingInput,
    ProvenancedInput,
    Result,
    UnsupportedScenario,
    format_inr,
    round_paise,
    round_tax_to_nearest_rupees,
    rupees_to_paise,
)
from app.engine.rules import RuleSet

Regime = Literal["new", "old"]
EntityType = Literal["individual", "huf", "trust"]


@dataclass(frozen=True)
class TaxProfile:
    member_id: str
    tax_year: str
    regime: Regime | None
    age_years: int | None
    is_resident: bool | None
    salary_gross_paise: int | None = None
    pension_gross_paise: int | None = None
    other_interest_paise: int | None = None
    deductions_paise: int | None = None
    has_special_rate_income: bool = False
    entity_type: EntityType = "individual"
    source: str = "user_stated"
    source_id: str | None = None


@dataclass(frozen=True)
class TaxBreakdown:
    taxable_income_paise: int
    slab_tax_paise: int
    rebate_paise: int
    marginal_relief_paise: int
    tax_after_rebate_paise: int
    surcharge_paise: int
    cess_paise: int
    total_tax_paise: int
    rule_ids: tuple[str, ...]
    steps: tuple[CalculationStep, ...]


def validate_profile_scope(profile: TaxProfile, rules: RuleSet) -> None:
    """Validate mandatory fields and engine scope guardrails (no defaults)."""
    if profile.entity_type != "individual":
        raise UnsupportedScenario(
            f"Entity type '{profile.entity_type}' is outside MVP scope (individuals only)."
        )
    if profile.tax_year != rules.tax_year:
        raise UnsupportedScenario(
            f"Tax year '{profile.tax_year}' does not match loaded rules '{rules.tax_year}'."
        )
    if profile.is_resident is None:
        raise MissingInput(
            "is_resident",
            f"Residential status is required for {profile.member_id}.",
        )
    if not profile.is_resident:
        raise UnsupportedScenario("Non-resident tax calculations are outside MVP scope.")
    if profile.has_special_rate_income:
        raise UnsupportedScenario(
            "Special-rate income (e.g. capital gains) is outside MVP scope."
        )
    if profile.regime is None:
        raise MissingInput("regime", f"Tax regime (new/old) is required for {profile.member_id}.")
    if profile.regime not in ("new", "old"):
        raise UnsupportedScenario(f"Unsupported tax regime: {profile.regime}")


def _compute_slab_tax(income_paise: int, slabs: list[list[int | None]]) -> tuple[int, list[str]]:
    """Compute progressive slab tax in exact integer paise."""
    if income_paise <= 0:
        return 0, []
    lower_paise = 0
    total_paise = Decimal("0")
    details: list[str] = []
    for upper_rupees, rate_pct in slabs:
        upper_paise = None if upper_rupees is None else rupees_to_paise(upper_rupees)
        if upper_paise is not None and income_paise <= lower_paise:
            break
        band_top = income_paise if upper_paise is None else min(income_paise, upper_paise)
        taxable_band = max(0, band_top - lower_paise)
        if taxable_band > 0 and rate_pct > 0:
            band_tax = Decimal(taxable_band) * Decimal(rate_pct) / Decimal(100)
            total_paise += band_tax
            details.append(
                f"{format_inr(taxable_band)} @ {rate_pct}% = {format_inr(round_paise(band_tax))}"
            )
        if upper_paise is None:
            break
        lower_paise = upper_paise
    return round_paise(total_paise), details


def taxable_income_from_profile(
    profile: TaxProfile,
    extra_interest_paise: int,
    rules: RuleSet,
) -> Result:
    """Derive taxable total income from salary/pension, interest, and verified deductions."""
    validate_profile_scope(profile, rules)
    if profile.salary_gross_paise is None and profile.pension_gross_paise is None:
        raise MissingInput(
            "income",
            f"Salary or pension gross income is required for {profile.member_id}.",
        )
    salary_or_pension = (profile.salary_gross_paise or 0) + (profile.pension_gross_paise or 0)
    other_interest = profile.other_interest_paise or 0

    std_rule = rules.require("std_deduction_salary")
    std_key = "new_rupees" if profile.regime == "new" else "old_rupees"
    std_cap_paise = rupees_to_paise(std_rule[std_key])
    std_deduction = min(salary_or_pension, std_cap_paise)
    rule_ids = ["std_deduction_salary"]
    steps = [
        CalculationStep(
            "Salary / pension gross",
            format_inr(salary_or_pension),
            value_paise=salary_or_pension,
        ),
        CalculationStep(
            f"Standard deduction ({profile.regime} regime)",
            f"min({format_inr(salary_or_pension)}, {format_inr(std_cap_paise)})",
            value_paise=std_deduction,
        ),
    ]

    total_interest = other_interest + extra_interest_paise
    if total_interest > 0:
        steps.append(
            CalculationStep(
                "Interest income", format_inr(total_interest), value_paise=total_interest
            )
        )

    manual_deductions = profile.deductions_paise or 0
    deposit_deduction = 0
    if profile.regime == "old":
        if profile.age_years is None:
            raise MissingInput(
                "age_years",
                f"Age is required for {profile.member_id} under the old regime.",
            )
        if manual_deductions > 0:
            steps.append(
                CalculationStep(
                    "Other eligible deductions",
                    format_inr(manual_deductions),
                    value_paise=manual_deductions,
                )
            )
        if total_interest > 0:
            dep_rule = rules.require("deposit_interest_deduction")
            cap_key = "senior_max_rupees" if profile.age_years >= 60 else "non_senior_max_rupees"
            cap_rupees = dep_rule.get(cap_key)
            if cap_rupees is None:
                raise MissingInput(
                    "deposit_interest_deduction",
                    f"Verified cap '{cap_key}' is missing in rules.",
                )
            cap_paise = rupees_to_paise(cap_rupees)
            deposit_deduction = min(total_interest, cap_paise)
            rule_ids.append("deposit_interest_deduction")
            steps.append(
                CalculationStep(
                    "Deposit interest deduction",
                    f"min({format_inr(total_interest)}, {format_inr(cap_paise)})",
                    value_paise=deposit_deduction,
                )
            )

    taxable = max(
        0,
        salary_or_pension
        - std_deduction
        + total_interest
        - (manual_deductions + deposit_deduction if profile.regime == "old" else 0),
    )
    return Result(
        value=taxable,
        unit="paise",
        formula_id="taxable_income_from_profile",
        inputs=(
            ProvenancedInput("salary_or_pension_paise", salary_or_pension, profile.source_id),
            ProvenancedInput("other_interest_paise", other_interest, profile.source_id),
            ProvenancedInput("extra_interest_paise", extra_interest_paise),
        ),
        steps=tuple(steps),
        rule_ids=tuple(rule_ids),
    )


def _apply_new_regime_rebate_and_relief(
    total_income_paise: int,
    slab_tax_paise: int,
    rules: RuleSet,
) -> tuple[int, int]:
    """Return (rebate_paise, marginal_relief_paise) under new regime rebate rule."""
    rebate_rule = rules.require("rebate_new")
    limit_paise = rupees_to_paise(rebate_rule["income_limit_rupees"])
    max_rebate_paise = rupees_to_paise(rebate_rule["max_rupees"])

    if total_income_paise <= limit_paise:
        return min(slab_tax_paise, max_rebate_paise), 0

    if rebate_rule.get("marginal_relief", False):
        excess_income_paise = total_income_paise - limit_paise
        if slab_tax_paise > excess_income_paise:
            return 0, slab_tax_paise - excess_income_paise
    return 0, 0


def _select_old_regime_slabs(
    profile: TaxProfile, rules: RuleSet
) -> tuple[list[list[int | None]], str]:
    if profile.age_years is None:
        raise MissingInput(
            "age_years",
            f"Age is required to select old-regime slabs for {profile.member_id}.",
        )
    old_rule = rules.require("old_regime_slabs")
    if profile.age_years >= 80:
        bucket = "super_senior_80_plus"
    elif profile.age_years >= 60:
        bucket = "senior_60_to_79"
    else:
        bucket = "below_60"
    slabs = old_rule.get(bucket)
    if not slabs:
        raise MissingInput("old_regime_slabs", f"Missing slab table for '{bucket}'.")
    return slabs, bucket


def _apply_old_regime_rebate(
    total_income_paise: int,
    slab_tax_paise: int,
    rules: RuleSet,
) -> int:
    rebate_rule = rules.require("rebate_old")
    limit_paise = rupees_to_paise(rebate_rule["income_limit_rupees"])
    max_rebate_paise = rupees_to_paise(rebate_rule["max_rupees"])
    if total_income_paise <= limit_paise:
        return min(slab_tax_paise, max_rebate_paise)
    return 0


def _compute_surcharge_with_marginal_relief(
    profile: TaxProfile,
    total_income_paise: int,
    tax_after_rebate_paise: int,
    rules: RuleSet,
) -> tuple[int, int, Decimal]:
    """Return (surcharge_paise, marginal_relief_paise, rate_pct) using verified surcharge tiers."""
    surcharge_rule = rules.require("surcharge")
    tiers = surcharge_rule.get("tiers")
    max_rupees = surcharge_rule.get("max_supported_income_rupees")
    if not tiers:
        raise UnsupportedScenario("Surcharge tiers are not configured in rules.")
    if max_rupees is not None and total_income_paise > rupees_to_paise(max_rupees):
        cap_display = format_inr(rupees_to_paise(max_rupees))
        raise UnsupportedScenario(
            f"Total income exceeds supported surcharge limit ({cap_display})."
        )

    # Identify active surcharge tier and its lower threshold.
    prev_upper_paise = 0
    active_rate_pct = Decimal("0")
    for upper_rupees, rate_pct in tiers:
        rate_dec = Decimal(str(rate_pct))
        if upper_rupees is None or total_income_paise <= rupees_to_paise(upper_rupees):
            active_rate_pct = rate_dec
            break
        prev_upper_paise = rupees_to_paise(upper_rupees)

    if active_rate_pct <= 0:
        return 0, 0, Decimal("0")

    raw_surcharge = round_paise(Decimal(tax_after_rebate_paise) * active_rate_pct / Decimal(100))

    # Marginal relief compares total tax+surcharge against tax+surcharge at previous threshold
    # plus the excess income over that threshold.
    threshold_tb = income_tax(
        profile, prev_upper_paise, rules, apply_surcharge=True
    )
    threshold_base_plus_surcharge = (
        threshold_tb.tax_after_rebate_paise + threshold_tb.surcharge_paise
    )
    excess_income_paise = total_income_paise - prev_upper_paise
    max_allowed = threshold_base_plus_surcharge + excess_income_paise
    actual = tax_after_rebate_paise + raw_surcharge

    if actual > max_allowed:
        relief = actual - max_allowed
        return max(0, raw_surcharge - relief), relief, active_rate_pct
    return raw_surcharge, 0, active_rate_pct


def income_tax(
    profile: TaxProfile,
    total_income_paise: int,
    rules: RuleSet,
    *,
    apply_surcharge: bool = True,
) -> TaxBreakdown:
    """Compute exact TaxBreakdown on taxable total income (new and old regimes)."""
    validate_profile_scope(profile, rules)
    if total_income_paise < 0:
        raise ValueError("total_income_paise cannot be negative")

    cess_rule = rules.require("cess")
    rounding_rule = rules.rules.get("rounding")
    round_multiple: int | None = None
    extra_rules: list[str] = []

    if rounding_rule is not None and rounding_rule.get("verified_by"):
        round_multiple = rounding_rule.get("round_tax_to_rupees")
        extra_rules.append("rounding")

    if profile.regime == "new":
        slabs_rule = rules.require("new_regime_slabs")
        slab_tax_paise, slab_details = _compute_slab_tax(total_income_paise, slabs_rule["slabs"])
        rebate_paise, relief_paise = _apply_new_regime_rebate_and_relief(
            total_income_paise, slab_tax_paise, rules
        )
        rule_ids = ["new_regime_slabs", "rebate_new", "cess", *extra_rules]
        rebate_label = "Rebate (new regime)"
    else:
        old_slabs, _bucket = _select_old_regime_slabs(profile, rules)
        slab_tax_paise, slab_details = _compute_slab_tax(total_income_paise, old_slabs)
        rebate_paise = _apply_old_regime_rebate(total_income_paise, slab_tax_paise, rules)
        relief_paise = 0
        rule_ids = ["old_regime_slabs", "rebate_old", "cess", *extra_rules]
        rebate_label = "Rebate (old regime)"

    tax_after_rebate = max(0, slab_tax_paise - rebate_paise - relief_paise)
    surcharge_paise = 0
    surcharge_relief = 0
    surcharge_rate = Decimal("0")
    if apply_surcharge and total_income_paise > rupees_to_paise(5_000_000):
        surcharge_paise, surcharge_relief, surcharge_rate = _compute_surcharge_with_marginal_relief(
            profile, total_income_paise, tax_after_rebate, rules
        )
        rule_ids.append("surcharge")

    cess_pct = Decimal(str(cess_rule["rate_pct"]))
    cess_paise = round_paise(Decimal(tax_after_rebate + surcharge_paise) * cess_pct / Decimal(100))
    total_tax = round_tax_to_nearest_rupees(
        tax_after_rebate + surcharge_paise + cess_paise, round_multiple
    )

    steps = [
        CalculationStep("Taxable total income", format_inr(total_income_paise), total_income_paise),
        CalculationStep(
            "Slab tax",
            "; ".join(slab_details) if slab_details else "0",
            slab_tax_paise,
        ),
    ]
    if rebate_paise:
        steps.append(CalculationStep(rebate_label, f"-{format_inr(rebate_paise)}", rebate_paise))
    if relief_paise:
        steps.append(
            CalculationStep("Marginal relief", f"-{format_inr(relief_paise)}", relief_paise)
        )
    if surcharge_paise or surcharge_relief:
        steps.append(
            CalculationStep(
                f"Surcharge ({surcharge_rate}%)",
                format_inr(surcharge_paise),
                surcharge_paise,
            )
        )
        if surcharge_relief:
            steps.append(
                CalculationStep(
                    "Surcharge marginal relief",
                    f"-{format_inr(surcharge_relief)}",
                    surcharge_relief,
                )
            )
    steps.append(
        CalculationStep(
            f"Health & education cess ({cess_pct}%)",
            f"{format_inr(tax_after_rebate + surcharge_paise)} × {cess_pct}%",
            cess_paise,
        )
    )
    steps.append(CalculationStep("Total tax", format_inr(total_tax), total_tax))

    return TaxBreakdown(
        taxable_income_paise=total_income_paise,
        slab_tax_paise=slab_tax_paise,
        rebate_paise=rebate_paise,
        marginal_relief_paise=relief_paise,
        tax_after_rebate_paise=tax_after_rebate,
        surcharge_paise=surcharge_paise,
        cess_paise=cess_paise,
        total_tax_paise=total_tax,
        rule_ids=tuple(rule_ids),
        steps=tuple(steps),
    )


def incremental_tax(
    profile: TaxProfile,
    base_income_paise: int,
    extra_interest_paise: int,
    rules: RuleSet,
) -> Result:
    """Compute exact tax(base + extra_interest) - tax(base). Handles rebate & marginal relief."""
    base_tb = income_tax(profile, base_income_paise, rules)
    with_tb = income_tax(profile, base_income_paise + extra_interest_paise, rules)
    diff = with_tb.total_tax_paise - base_tb.total_tax_paise
    rule_ids = tuple(dict.fromkeys([*base_tb.rule_ids, *with_tb.rule_ids]))
    return Result(
        value=diff,
        unit="paise",
        formula_id="incremental_tax",
        inputs=(
            ProvenancedInput("base_income_paise", base_income_paise, profile.source_id),
            ProvenancedInput("extra_interest_paise", extra_interest_paise),
        ),
        steps=(
            CalculationStep(
                "Tax on base income",
                format_inr(base_tb.total_tax_paise),
                base_tb.total_tax_paise,
            ),
            CalculationStep(
                "Tax with added interest",
                format_inr(with_tb.total_tax_paise),
                with_tb.total_tax_paise,
            ),
            CalculationStep(
                "Incremental tax",
                f"{format_inr(with_tb.total_tax_paise)} - {format_inr(base_tb.total_tax_paise)}",
                diff,
            ),
        ),
        rule_ids=rule_ids,
        assumptions=(
            "Computed as tax(base + extra_interest) minus tax(base) "
            "rather than slab rate × interest.",
        ),
        metadata={"base_breakdown": base_tb, "with_interest_breakdown": with_tb},
    )
