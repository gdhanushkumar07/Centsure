"""Missing-input gate executed before running calculation engine scenarios."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.answering.planner import ALLOWED_DESTINATIONS, Plan
from app.engine.tax import TaxProfile
from app.retrieval.repository import ScopedFD


@dataclass(frozen=True)
class RequiredInput:
    key: str
    label: str
    type: str
    why: str
    options: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "key": self.key,
            "label": self.label,
            "type": self.type,
            "why": self.why,
        }
        if self.options:
            payload["options"] = list(self.options)
        return payload


def check_required_inputs(
    plan: Plan,
    supplied: dict[str, Any],
    *,
    target_fd: ScopedFD | None = None,
    dest_profile: TaxProfile | None = None,
) -> list[RequiredInput]:
    """Return missing inputs required before calculating an answer."""
    missing: list[RequiredInput] = []

    if plan.intent != "MOVE_FD_TAX":
        return missing

    if plan.wants_premature_net:
        has_rate = (
            supplied.get("held_period_rate_bps") is not None
            or (target_fd is not None and target_fd.held_period_rate_bps is not None)
        )
        if not has_rate:
            missing.append(
                RequiredInput(
                    key="held_period_rate",
                    label="What is the bank's interest rate for the period actually held?",
                    type="number",
                    why="Premature-withdrawal penalty is known, but the held-period card rate "
                    "is needed to compute the net benefit of breaking the FD.",
                )
            )
            return missing

    destination = supplied.get("destination") or plan.destination
    if not destination:
        missing.append(
            RequiredInput(
                key="destination",
                label="Where will the money go?",
                type="choice",
                options=ALLOWED_DESTINATIONS,
                why="Each option is taxed differently.",
            )
        )
        return missing

    if destination in ("parent", "adult_child"):
        if dest_profile is None:
            missing.append(
                RequiredInput(
                    key="destination_member_id",
                    label=f"Which {destination.replace('_', ' ')} will receive the FD?",
                    type="text",
                    why="Recipient's income, age, regime, and residency are needed to compute tax.",
                )
            )
        else:
            if dest_profile.is_resident is None:
                missing.append(
                    RequiredInput(
                        key="is_resident",
                        label="Is the recipient a resident for tax year 2026-27?",
                        type="boolean",
                        why="Non-resident calculations are outside MVP scope.",
                    )
                )
            if dest_profile.regime is None:
                missing.append(
                    RequiredInput(
                        key="regime",
                        label="Which tax regime does the recipient use?",
                        type="choice",
                        options=("new", "old"),
                        why="Tax slabs and rebate rules differ between regimes.",
                    )
                )
            if dest_profile.salary_gross_paise is None and dest_profile.pension_gross_paise is None:
                missing.append(
                    RequiredInput(
                        key="income",
                        label="What is the recipient's gross salary or pension income?",
                        type="number",
                        why=(
                            "Incremental tax depends on total income including "
                            "the shifted interest."
                        ),
                    )
                )
            if dest_profile.regime == "old" and dest_profile.age_years is None:
                missing.append(
                    RequiredInput(
                        key="age_years",
                        label="What is the recipient's age?",
                        type="number",
                        why="Old-regime slab thresholds depend on age bracket.",
                    )
                )

    return missing
