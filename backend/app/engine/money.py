"""Pure Decimal money helpers, Indian formatting, and engine result contracts.

No floats are used for financial calculations.
Money is integer paise at boundaries; rates are integer basis points (710 = 7.10%).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

HUNDRED = Decimal("100")
TEN_THOUSAND = Decimal("10000")
PAISE_QUANT = Decimal("1")
PCT_QUANT = Decimal("0.01")


class MissingInput(Exception):
    """Raised when a calculation cannot proceed without a user- or document-supplied value."""

    def __init__(self, field_name: str, why_needed: str) -> None:
        self.field = field_name
        self.why_needed = why_needed
        super().__init__(f"Missing required input '{field_name}': {why_needed}")


class UnsupportedScenario(Exception):
    """Raised when a request falls outside the supported calculation engine scope."""

    def __init__(self, reason: str, code: str = "UNSUPPORTED") -> None:
        self.reason = reason
        self.code = code
        super().__init__(reason)


@dataclass(frozen=True)
class ProvenancedInput:
    name: str
    value: Any
    source_id: str | None = None


@dataclass(frozen=True)
class CalculationStep:
    label: str
    expression: str
    value_paise: int | None = None
    value_text: str | None = None


@dataclass(frozen=True)
class Result:
    value: int | Decimal | dict[str, Any]
    unit: str
    formula_id: str
    inputs: tuple[ProvenancedInput, ...] = ()
    steps: tuple[CalculationStep, ...] = ()
    rule_ids: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)


def rupees_to_paise(rupees: int | Decimal | str) -> int:
    """Convert exact rupees to integer paise with ROUND_HALF_UP."""
    if isinstance(rupees, float):
        raise TypeError("float is not allowed for money; use int, Decimal, or str")
    val = (Decimal(str(rupees)) * HUNDRED).quantize(PAISE_QUANT, rounding=ROUND_HALF_UP)
    return int(val)


def paise_to_rupees(paise: int) -> Decimal:
    """Convert integer paise to exact Decimal rupees."""
    if isinstance(paise, bool) or not isinstance(paise, int):
        raise TypeError("paise must be an int")
    return (Decimal(paise) / HUNDRED).quantize(PCT_QUANT, rounding=ROUND_HALF_UP)


def bps_to_rate(bps: int) -> Decimal:
    """Convert integer basis points (710) to Decimal ratio (0.0710)."""
    if isinstance(bps, bool) or not isinstance(bps, int):
        raise TypeError("bps must be an int")
    return Decimal(bps) / TEN_THOUSAND


def pct_of_paise(paise: int, bps: int) -> int:
    """Compute exact rounded paise = paise * (bps / 10000)."""
    raw = Decimal(paise) * Decimal(bps) / TEN_THOUSAND
    return int(raw.quantize(PAISE_QUANT, rounding=ROUND_HALF_UP))


def round_paise(value: Decimal) -> int:
    """Round a Decimal paise quantity to integer paise (ROUND_HALF_UP)."""
    return int(value.quantize(PAISE_QUANT, rounding=ROUND_HALF_UP))


def round_tax_to_nearest_rupees(tax_paise: int, multiple_rupees: int | None) -> int:
    """Optionally round tax to the nearest multiple of rupees (e.g. 10). None = exact paise."""
    if multiple_rupees is None or multiple_rupees <= 0:
        return tax_paise
    step_paise = Decimal(multiple_rupees * 100)
    rounded_steps = (Decimal(tax_paise) / step_paise).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    return int(rounded_steps * step_paise)


def format_indian_number(n: int) -> str:
    """Format a non-negative integer with Indian digit grouping (e.g. 5800000 -> 58,00,000)."""
    s = str(abs(n))
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    groups: list[str] = []
    while len(head) > 2:
        groups.append(head[-2:])
        head = head[:-2]
    if head:
        groups.append(head)
    return ",".join(reversed(groups)) + "," + tail


def format_inr(paise: int, *, show_zero_paise: bool = False) -> str:
    """Format integer paise as Indian Rupee display string (e.g. ₹9,230 or ₹2,307.50)."""
    if isinstance(paise, bool) or not isinstance(paise, int):
        raise TypeError("paise must be an int")
    sign = "-" if paise < 0 else ""
    rupees, rem = divmod(abs(paise), 100)
    grouped = format_indian_number(rupees)
    if show_zero_paise or rem:
        return f"{sign}₹{grouped}.{rem:02d}"
    return f"{sign}₹{grouped}"


def money_payload(paise: int, *, show_zero_paise: bool = False) -> dict[str, Any]:
    """API money envelope matching API_DESIGN.md §1."""
    return {"paise": paise, "display": format_inr(paise, show_zero_paise=show_zero_paise)}


def format_bps(bps: int) -> str:
    """Format basis points as percentage string (710 -> '7.10%')."""
    pct = (Decimal(bps) / HUNDRED).quantize(PCT_QUANT, rounding=ROUND_HALF_UP)
    return f"{pct}%"
