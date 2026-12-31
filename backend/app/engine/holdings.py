"""Pure holdings, allocation, and FD interest calculations (no DB/network/LLM)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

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
)

ApportionmentMode = Literal["payout_quarters", "act_365"]


@dataclass(frozen=True)
class Holding:
    holding_id: str
    kind: Literal["bank", "fd", "mf"]
    amount_paise: int
    as_of_date: date
    source_id: str | None = None
    member_id: str | None = None
    institution: str | None = None


@dataclass(frozen=True)
class FixedDeposit:
    fd_id: str
    principal_paise: int
    rate_bps: int
    payout: Literal["monthly", "quarterly", "annual", "cumulative"]
    start_date: date
    maturity_date: date
    premature_penalty_bps: int | None = None
    held_period_rate_bps: int | None = None
    institution: str | None = None
    member_id: str | None = None
    source_id: str | None = None


def total_assets(holdings: list[Holding], as_of: date | None = None) -> Result:
    """Sum tracked financial assets (bank, FD, MF) without assuming missing amounts."""
    if not holdings:
        return Result(
            value=0,
            unit="paise",
            formula_id="total_assets",
            inputs=(),
            steps=(CalculationStep("No holdings provided", "0", value_paise=0),),
            assumptions=("Scope includes tracked financial assets (bank, FD, MF) only.",),
        )

    total = 0
    inputs: list[ProvenancedInput] = []
    warnings: list[str] = []
    for h in holdings:
        if h.amount_paise is None:  # type: ignore[comparison-overlap]
            raise MissingInput("amount_paise", f"Amount is missing for holding {h.holding_id}.")
        if h.amount_paise < 0:
            raise ValueError(f"Holding {h.holding_id} has negative amount.")
        total += h.amount_paise
        inputs.append(ProvenancedInput(h.holding_id, h.amount_paise, h.source_id))
        if as_of is not None and h.as_of_date != as_of:
            warnings.append(
                f"Holding {h.holding_id} is valued as of {h.as_of_date.isoformat()}, "
                f"not {as_of.isoformat()}."
            )

    return Result(
        value=total,
        unit="paise",
        formula_id="total_assets",
        inputs=tuple(inputs),
        steps=(
            CalculationStep(
                label=f"Sum of {len(holdings)} holding(s)",
                expression=" + ".join(format_inr(h.amount_paise) for h in holdings),
                value_paise=total,
            ),
        ),
        assumptions=("Scope includes tracked financial assets (bank, FD, MF) only.",),
        warnings=tuple(warnings),
        metadata={"as_of": as_of.isoformat() if as_of else None, "count": len(holdings)},
    )


def allocation(holdings: list[Holding]) -> Result:
    """Compute allocation by asset kind whose percentages sum to exact 100.00."""
    totals: dict[str, int] = {"fd": 0, "mf": 0, "bank": 0}
    for h in holdings:
        if h.kind not in totals:
            raise UnsupportedScenario(f"Unsupported holding kind: {h.kind}")
        totals[h.kind] += h.amount_paise

    grand_total = sum(totals.values())
    if grand_total == 0:
        raise MissingInput("holdings", "Cannot compute allocation percentages with zero assets.")

    # Convert to hundredths of a percent (10000 = 100.00%) using largest-remainder method.
    target = 10_000
    floors: dict[str, int] = {}
    remainders: list[tuple[Decimal, str]] = []
    for kind, amt in totals.items():
        exact = Decimal(amt) * Decimal(target) / Decimal(grand_total)
        floor_val = int(exact)
        floors[kind] = floor_val
        remainders.append((exact - Decimal(floor_val), kind))

    leftover = target - sum(floors.values())
    for _, kind in sorted(remainders, key=lambda x: (-x[0], x[1]))[:leftover]:
        floors[kind] += 1

    pcts = {
        kind: (Decimal(bp) / Decimal(100)).quantize(Decimal("0.01"))
        for kind, bp in floors.items()
    }
    assert sum(pcts.values()) == Decimal("100.00")

    return Result(
        value={
            "total_paise": grand_total,
            "buckets": {
                kind: {
                    "amount_paise": totals[kind],
                    "percent": str(pcts[kind]),
                }
                for kind in ("fd", "mf", "bank")
            },
        },
        unit="allocation",
        formula_id="allocation",
        inputs=tuple(ProvenancedInput(h.holding_id, h.amount_paise, h.source_id) for h in holdings),
        steps=tuple(
            CalculationStep(
                label=f"{kind.upper()} share",
                expression=f"{format_inr(totals[kind])} / {format_inr(grand_total)}",
                value_text=f"{pcts[kind]}%",
            )
            for kind in ("fd", "mf", "bank")
        ),
        assumptions=("Percentages rounded via largest-remainder method to sum to 100.00%.",),
    )


def annual_interest(fd: FixedDeposit) -> Result:
    """Compute annual simple interest on a non-cumulative FD."""
    if fd.principal_paise <= 0:
        raise ValueError("FD principal must be positive.")
    if fd.payout == "cumulative":
        raise UnsupportedScenario(
            "Cumulative FDs are outside MVP scope until compounding accrual splitting is supported."
        )

    interest_paise = pct_of_paise(fd.principal_paise, fd.rate_bps)
    return Result(
        value=interest_paise,
        unit="paise",
        formula_id="annual_interest",
        inputs=(
            ProvenancedInput("principal_paise", fd.principal_paise, fd.source_id),
            ProvenancedInput("rate_bps", fd.rate_bps, fd.source_id),
        ),
        steps=(
            CalculationStep(
                label="Annual FD interest",
                expression=f"{format_inr(fd.principal_paise)} × {format_bps(fd.rate_bps)}",
                value_paise=interest_paise,
            ),
        ),
        assumptions=("Simple annualised interest for non-cumulative payout FD.",),
    )


def _count_quarterly_payouts(from_date: date, to_date: date) -> int:
    """Count standard Indian FY quarter-end payout dates inside [from_date, to_date]."""
    quarters = [
        date(year, month, day)
        for year in range(from_date.year, to_date.year + 1)
        for month, day in ((3, 31), (6, 30), (9, 30), (12, 31))
    ]
    return sum(1 for q in quarters if from_date <= q <= to_date)


def interest_in_tax_year(
    fd: FixedDeposit,
    from_date: date,
    to_date: date,
    *,
    mode: ApportionmentMode = "payout_quarters",
) -> Result:
    """Compute FD interest falling inside [from_date, to_date] (inclusive).

    Supports two explicit conventions:
    - 'payout_quarters' (default for quarterly payout FDs): counts quarter-end dates
      (30 Jun, 30 Sep, 31 Dec, 31 Mar) in the window and allocates annual_interest * q / 4.
    - 'act_365': exact inclusive day count / 365.
    """
    if fd.payout == "cumulative":
        raise UnsupportedScenario(
            "Cumulative FDs are outside MVP scope until compounding accrual splitting is supported."
        )
    if to_date < from_date:
        raise ValueError("to_date must be on or after from_date.")

    eff_start = max(from_date, fd.start_date)
    eff_end = min(to_date, fd.maturity_date)
    if eff_end < eff_start:
        return Result(
            value=0,
            unit="paise",
            formula_id=f"interest_in_tax_year:{mode}",
            inputs=(
                ProvenancedInput("from_date", from_date.isoformat()),
                ProvenancedInput("to_date", to_date.isoformat()),
            ),
            steps=(CalculationStep("Window outside FD term", "0", value_paise=0),),
        )

    annual_res = annual_interest(fd)
    annual_paise = int(annual_res.value)  # type: ignore[arg-type]

    if mode == "payout_quarters":
        if fd.payout != "quarterly":
            raise UnsupportedScenario(
                f"payout_quarters mode requires quarterly payout FD (got '{fd.payout}')."
            )
        q_count = _count_quarterly_payouts(eff_start, eff_end)
        value_paise = round_paise(Decimal(annual_paise) * Decimal(q_count) / Decimal(4))
        expr = f"{format_inr(annual_paise)} × {q_count}/4 quarters"
        assumption = (
            "Apportioned by standard quarter-end payout dates (30 Jun, 30 Sep, 31 Dec, 31 Mar)."
        )
        meta = {"mode": mode, "quarters": q_count}
    elif mode == "act_365":
        days = (eff_end - eff_start).days + 1
        value_paise = round_paise(Decimal(annual_paise) * Decimal(days) / Decimal(365))
        expr = f"{format_inr(annual_paise)} × {days}/365 days"
        assumption = "Apportioned by exact inclusive day count over a 365-day year."
        meta = {"mode": mode, "days": days}
    else:
        raise ValueError(f"Unknown apportionment mode: {mode}")

    return Result(
        value=value_paise,
        unit="paise",
        formula_id=f"interest_in_tax_year:{mode}",
        inputs=(
            *annual_res.inputs,
            ProvenancedInput("from_date", from_date.isoformat()),
            ProvenancedInput("to_date", to_date.isoformat()),
        ),
        steps=(
            *annual_res.steps,
            CalculationStep("Apportioned interest", expr, value_paise=value_paise),
        ),
        assumptions=(assumption,),
        metadata=meta,
    )
