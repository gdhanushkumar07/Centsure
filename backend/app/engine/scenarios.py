"""Move-FD scenarios, TDS estimator, and premature-withdrawal cost (pure functions)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Literal

from app.engine.holdings import (
    ApportionmentMode,
    FixedDeposit,
    annual_interest,
    interest_in_tax_year,
)
from app.engine.money import (
    CalculationStep,
    MissingInput,
    ProvenancedInput,
    Result,
    UnsupportedScenario,
    format_bps,
    format_inr,
    pct_of_paise,
    round_paise,
    rupees_to_paise,
)
from app.engine.rules import RuleSet
from app.engine.tax import TaxProfile, incremental_tax, taxable_income_from_profile

Destination = Literal[
    "another_bank_same_name",
    "spouse",
    "minor_child",
    "sons_wife",
    "parent",
    "adult_child",
    "other_investment",
]


@dataclass(frozen=True)
class Scenario:
    destination: str
    full_year_saving_paise: int
    tax_year_saving_paise: int | None
    annual_interest_paise: int
    shifted_interest_paise: int | None
    source_full_year_tax_paise: int
    dest_full_year_tax_paise: int
    source_tax_year_tax_paise: int | None
    dest_tax_year_tax_paise: int | None
    status: Literal["ESTIMATE", "UNSUPPORTED"]
    formula_id: str
    rule_ids: tuple[str, ...]
    steps: tuple[CalculationStep, ...]
    assumptions: tuple[str, ...]
    missing_information: tuple[str, ...] = ()
    tds_note: str | None = None
    metadata: dict[str, object] = field(default_factory=dict)


def _tax_year_end(tax_year: str) -> date:
    """Parse '2026-27' -> date(2027, 3, 31)."""
    start_year = int(tax_year.split("-", 1)[0])
    return date(start_year + 1, 3, 31)


def estimate_tds(
    bank_interest_paise: int,
    *,
    is_senior: bool,
    rules: RuleSet,
    source_id: str | None = None,
) -> Result:
    """Estimate bank FD TDS per bank under the verified tds_bank_interest rule."""
    if bank_interest_paise < 0:
        raise ValueError("bank_interest_paise cannot be negative")

    tds_rule = rules.require("tds_bank_interest")
    threshold_key = "senior_threshold_rupees" if is_senior else "threshold_rupees"
    threshold_paise = rupees_to_paise(tds_rule[threshold_key])
    rate_pct = Decimal(str(tds_rule["rate_pct"]))
    rate_bps = int(rate_pct * Decimal(100))

    triggers = bank_interest_paise > threshold_paise
    tds_paise = pct_of_paise(bank_interest_paise, rate_bps) if triggers else 0

    return Result(
        value=tds_paise,
        unit="paise",
        formula_id="estimate_tds",
        inputs=(
            ProvenancedInput("bank_interest_paise", bank_interest_paise, source_id),
            ProvenancedInput("is_senior", is_senior),
        ),
        steps=(
            CalculationStep(
                "Annual interest from bank",
                format_inr(bank_interest_paise),
                bank_interest_paise,
            ),
            CalculationStep(
                "TDS threshold",
                format_inr(threshold_paise),
                threshold_paise,
            ),
            CalculationStep(
                "Estimated TDS",
                f"{format_inr(bank_interest_paise)} × {format_bps(rate_bps)}"
                if triggers
                else "0 (at or below threshold)",
                tds_paise,
            ),
        ),
        rule_ids=("tds_bank_interest",),
        assumptions=(
            "Assumes no other interest from the same bank in the tax year.",
            "TDS is tax deducted at source, not necessarily the final tax liability.",
        ),
        metadata={"triggers": triggers, "threshold_paise": threshold_paise, "rate_bps": rate_bps},
    )


def premature_cost(
    fd: FixedDeposit,
    move_date: date | None,
    held_period_rate_bps: int | None = None,
) -> Result:
    """Compute premature-withdrawal cost. Raises MissingInput when held-period rate is unknown."""
    if move_date is None:
        raise MissingInput("move_date", "Exit date is needed to compute elapsed holding period.")

    eff_held_rate = (
        held_period_rate_bps if held_period_rate_bps is not None else fd.held_period_rate_bps
    )
    if eff_held_rate is None:
        raise MissingInput(
            "held_period_rate",
            "Bank's interest rate for the period actually held is needed for the net benefit.",
        )
    if fd.premature_penalty_bps is None:
        raise MissingInput(
            "premature_penalty_bps",
            "Premature closure penalty rate is missing from the FD statement.",
        )

    elapsed_days = (move_date - fd.start_date).days
    if elapsed_days < 0:
        raise ValueError("move_date cannot be before FD start_date.")

    contract_interest = round_paise(
        Decimal(fd.principal_paise)
        * Decimal(fd.rate_bps)
        / Decimal(10_000)
        * Decimal(elapsed_days)
        / Decimal(365)
    )
    net_rate_bps = max(0, eff_held_rate - fd.premature_penalty_bps)
    earned_interest = round_paise(
        Decimal(fd.principal_paise)
        * Decimal(net_rate_bps)
        / Decimal(10_000)
        * Decimal(elapsed_days)
        / Decimal(365)
    )
    cost_paise = max(0, contract_interest - earned_interest)

    return Result(
        value=cost_paise,
        unit="paise",
        formula_id="premature_cost",
        inputs=(
            ProvenancedInput("principal_paise", fd.principal_paise, fd.source_id),
            ProvenancedInput("rate_bps", fd.rate_bps, fd.source_id),
            ProvenancedInput("held_period_rate_bps", eff_held_rate),
            ProvenancedInput("premature_penalty_bps", fd.premature_penalty_bps, fd.source_id),
            ProvenancedInput("move_date", move_date.isoformat()),
        ),
        steps=(
            CalculationStep("Elapsed days", f"{elapsed_days} days"),
            CalculationStep(
                "Interest at contractual rate",
                format_inr(contract_interest),
                contract_interest,
            ),
            CalculationStep(
                f"Interest at held-period rate less penalty ({format_bps(net_rate_bps)})",
                format_inr(earned_interest),
                earned_interest,
            ),
            CalculationStep("Premature withdrawal cost", format_inr(cost_paise), cost_paise),
        ),
        assumptions=("Computed using simple interest and ACT/365 elapsed days.",),
        metadata={"elapsed_days": elapsed_days, "net_rate_bps": net_rate_bps},
    )


def move_fd_scenario(
    fd: FixedDeposit,
    destination: str | None,
    move_date: date | None,
    source_profile: TaxProfile,
    dest_profile: TaxProfile | None,
    rules: RuleSet,
    *,
    apportionment_mode: ApportionmentMode = "payout_quarters",
    dest_existing_bank_interest_paise: int | None = None,
) -> Scenario:
    """Evaluate tax impact of moving/gifting a fixed deposit."""
    if not destination:
        raise MissingInput(
            "destination",
            "Tax outcome depends on whether the FD moves to another bank (same name), "
            "a spouse/minor child, a parent/adult child, or another investment.",
        )

    if destination == "other_investment":
        raise UnsupportedScenario(
            "Reinvesting in another instrument involves capital-gains rules and unknown "
            "future returns, which are declined in the MVP."
        )

    ann_res = annual_interest(fd)
    ann_int = int(ann_res.value)  # type: ignore[arg-type]

    if destination == "another_bank_same_name":
        return Scenario(
            destination=destination,
            full_year_saving_paise=0,
            tax_year_saving_paise=0,
            annual_interest_paise=ann_int,
            shifted_interest_paise=0,
            source_full_year_tax_paise=0,
            dest_full_year_tax_paise=0,
            source_tax_year_tax_paise=0,
            dest_tax_year_tax_paise=0,
            status="ESTIMATE",
            formula_id="move_fd:same_owner",
            rule_ids=(),
            steps=(
                CalculationStep("Annual FD interest", format_inr(ann_int), ann_int),
                CalculationStep("Income-tax change", format_inr(0), 0),
            ),
            assumptions=("Ownership does not change; total taxable interest remains the same.",),
            tds_note=(
                "TDS deduction across banks may change, but TDS is not the final tax liability."
            ),
        )

    clubbing_rule = rules.require("clubbing")
    clubbed_destinations = set(clubbing_rule.get("applies_to", []))
    if destination in clubbed_destinations:
        return Scenario(
            destination=destination,
            full_year_saving_paise=0,
            tax_year_saving_paise=0,
            annual_interest_paise=ann_int,
            shifted_interest_paise=0,
            source_full_year_tax_paise=0,
            dest_full_year_tax_paise=0,
            source_tax_year_tax_paise=0,
            dest_tax_year_tax_paise=0,
            status="ESTIMATE",
            formula_id="move_fd:clubbing",
            rule_ids=("clubbing",),
            steps=(
                CalculationStep("Annual FD interest", format_inr(ann_int), ann_int),
                CalculationStep("Tax saving (clubbed back)", format_inr(0), 0),
            ),
            assumptions=(
                f"Interest on a gift to '{destination}' is clubbed back to the transferor "
                "under the clubbing rule.",
                "Statutory exceptions to clubbing are not modelled in the MVP.",
            ),
        )

    if destination not in ("parent", "adult_child"):
        raise UnsupportedScenario(f"Unsupported destination kind: {destination}")

    if dest_profile is None:
        raise MissingInput(
            "destination_profile",
            f"Recipient ({destination}) income, age, regime, and residency are required.",
        )

    # Full-year calculation for both source and recipient.
    src_base = int(taxable_income_from_profile(source_profile, 0, rules).value)  # type: ignore[arg-type]
    dst_base = int(taxable_income_from_profile(dest_profile, 0, rules).value)  # type: ignore[arg-type]

    src_full = incremental_tax(source_profile, src_base, ann_int, rules)
    dst_full = incremental_tax(dest_profile, dst_base, ann_int, rules)
    full_saving = int(src_full.value) - int(dst_full.value)  # type: ignore[arg-type]

    rule_ids = list(dict.fromkeys([*src_full.rule_ids, *dst_full.rule_ids]))
    steps = [
        CalculationStep("Annual FD interest", format_inr(ann_int), ann_int),
        CalculationStep(
            f"{source_profile.member_id} added full-year tax",
            format_inr(int(src_full.value)),  # type: ignore[arg-type]
            int(src_full.value),  # type: ignore[arg-type]
        ),
        CalculationStep(
            f"{dest_profile.member_id} added full-year tax",
            format_inr(int(dst_full.value)),  # type: ignore[arg-type]
            int(dst_full.value),  # type: ignore[arg-type]
        ),
        CalculationStep("Full-year tax difference", format_inr(full_saving), full_saving),
    ]

    shifted_int: int | None = None
    src_ty_tax: int | None = None
    dst_ty_tax: int | None = None
    ty_saving: int | None = None
    missing_info: list[str] = []

    if move_date is not None:
        ty_end = _tax_year_end(rules.tax_year)
        shifted_res = interest_in_tax_year(fd, move_date, ty_end, mode=apportionment_mode)
        shifted_int = int(shifted_res.value)  # type: ignore[arg-type]
        src_ty = incremental_tax(source_profile, src_base, shifted_int, rules)
        dst_ty = incremental_tax(dest_profile, dst_base, shifted_int, rules)
        src_ty_tax = int(src_ty.value)  # type: ignore[arg-type]
        dst_ty_tax = int(dst_ty.value)  # type: ignore[arg-type]
        ty_saving = src_ty_tax - dst_ty_tax
        steps.append(
            CalculationStep(
                f"Interest remaining in TY {rules.tax_year} (from {move_date.isoformat()})",
                format_inr(shifted_int),
                shifted_int,
            )
        )
        steps.append(
            CalculationStep(
                f"TY {rules.tax_year} tax difference",
                format_inr(ty_saving),
                ty_saving,
            )
        )
    else:
        missing_info.append("Move date, needed for the remaining tax-year saving.")

    if fd.held_period_rate_bps is None:
        missing_info.append(
            "Bank rate for the period held, needed for net benefit after premature withdrawal."
        )

    tds_note: str | None = None
    if dest_existing_bank_interest_paise is not None:
        if dest_profile.age_years is None:
            missing_info.append("Recipient age, needed to check the senior TDS threshold.")
        else:
            combined = dest_existing_bank_interest_paise + ann_int
            tds_res = estimate_tds(combined, is_senior=dest_profile.age_years >= 60, rules=rules)
            rule_ids = list(dict.fromkeys([*rule_ids, *tds_res.rule_ids]))
            if tds_res.metadata["triggers"]:
                tds_note = (
                    f"TDS can trigger on combined interest of {format_inr(combined)} "
                    f"(estimated TDS {format_inr(int(tds_res.value))}) even if final tax is nil."  # type: ignore[arg-type]
                )

    return Scenario(
        destination=destination,
        full_year_saving_paise=full_saving,
        tax_year_saving_paise=ty_saving,
        annual_interest_paise=ann_int,
        shifted_interest_paise=shifted_int,
        source_full_year_tax_paise=int(src_full.value),  # type: ignore[arg-type]
        dest_full_year_tax_paise=int(dst_full.value),  # type: ignore[arg-type]
        source_tax_year_tax_paise=src_ty_tax,
        dest_tax_year_tax_paise=dst_ty_tax,
        status="ESTIMATE",
        formula_id=f"move_fd:{destination}",
        rule_ids=tuple(rule_ids),
        steps=tuple(steps),
        assumptions=(
            "The gift is genuine and irrevocable.",
            "Recipient's stated income is complete.",
            f"Interest apportionment convention: {apportionment_mode}.",
        ),
        missing_information=tuple(missing_info),
        tds_note=tds_note,
        metadata={"apportionment_mode": apportionment_mode},
    )
