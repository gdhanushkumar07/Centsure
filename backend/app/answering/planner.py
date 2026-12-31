"""Planner mapping user question + supplied inputs into a closed JSON Plan schema.

CRITICAL: The planner NEVER receives document text (prompt-injection boundary).
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from app.answering.llm import GroqLLMClient, LLMUnavailableError

Intent = Literal[
    "NET_WORTH",
    "HOLDING_LOOKUP",
    "AGGREGATE",
    "ALLOCATION",
    "FD_INTEREST",
    "MOVE_FD_TAX",
    "TAX_GAPS",
    "DOCUMENT_QA",
    "UNSUPPORTED",
]

ALLOWED_DESTINATIONS = (
    "another_bank_same_name",
    "spouse",
    "minor_child",
    "adult_child",
    "parent",
    "other_investment",
)

PLANNER_SYSTEM_PROMPT = """You classify a personal finance question into one strict JSON object.
You never compute numbers and never see document text.
Return ONLY valid JSON with these keys:
- intent: one of NET_WORTH, HOLDING_LOOKUP, AGGREGATE, ALLOCATION, FD_INTEREST,
  MOVE_FD_TAX, TAX_GAPS, DOCUMENT_QA, UNSUPPORTED
- asset_kind: "fd" | "mf" | "bank" | null
- member_hint: string | null
- institution_hint: string | null
- destination: "another_bank_same_name" | "spouse" | "minor_child" |
  "adult_child" | "parent" | "other_investment" | null
- wants_largest: boolean
- wants_premature_net: boolean
- unsupported_reason: string | null

Mark capital gains, reinvesting in another instrument, insurance cover, inheritance,
property, stock/market predictions, crypto, and advice requests as UNSUPPORTED.
"""


class Plan(BaseModel):
    intent: Intent
    asset_kind: Literal["fd", "mf", "bank"] | None = None
    member_hint: str | None = None
    institution_hint: str | None = None
    destination: str | None = None
    destination_member_id: str | None = None
    move_date: str | None = None
    amount_paise_hint: int | None = None
    wants_largest: bool = False
    wants_premature_net: bool = False
    unsupported_reason: str | None = None
    planner_source: str = Field(default="rule_fallback")


def _extract_amount_paise_hint(text: str) -> int | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(lakh|lakhs|lac|crore|cr)\b", text, re.IGNORECASE)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2).lower()
    rupees = val * (10_000_000 if unit in ("crore", "cr") else 100_000)
    return int(round(rupees * 100))


def _detect_member_hint(low: str) -> str | None:
    for name in ("arjun", "priya", "kamala", "anaya", "iyer", "ramesh"):
        if re.search(rf"\b{name}\b", low):
            return name
    return None


def _detect_institution_hint(low: str) -> str | None:
    if "sahyadri" in low:
        return "sahyadri"
    if "deccan" in low:
        return "deccan"
    return None


def rule_based_plan(text: str, supplied: dict[str, Any] | None = None) -> Plan:
    """Deterministic fallback planner used when LLM is disabled or fails."""
    sup = supplied or {}
    low = text.strip().lower()
    member_hint = _detect_member_hint(low)
    inst_hint = _detect_institution_hint(low)
    amt_hint = _extract_amount_paise_hint(low)

    # Unsupported / out-of-scope checks (including Decision D6: capital gains declined).
    unsupported_checks = [
        (("capital gain", "reinvest", "switch to equity", "move to mutual fund", "sell stock"),
         "Capital-gains and reinvest-in-another-instrument scenarios are declined in the MVP."),
        (("insurance", "term cover", "life cover", "health policy", "mediclaim"),
         "Insurance policies are not tracked in the MVP."),
        (("property", "real estate", "house value", "flat value"),
         "Real estate and property assets are not tracked in the MVP."),
        (("inherit", "my will", "last will", "estate plan", "succession", "nominee law"),
         "Inheritance planning is outside MVP scope."),
        (("predict", "nifty next", "best fund", "should i buy", "should i invest", "stock tip"),
         "Market predictions and investment recommendations are outside MVP scope."),
        (("crypto", "bitcoin", "ethereum"),
         "Cryptocurrency assets are not tracked in the MVP."),
        (("itr", "file return", "tax filing"),
         "ITR filing is outside MVP scope."),
    ]
    for keywords, reason in unsupported_checks:
        if any(re.search(rf"\b{re.escape(k)}\b", low) for k in keywords):
            return Plan(
                intent="UNSUPPORTED",
                member_hint=member_hint,
                unsupported_reason=reason,
                planner_source="rule_fallback",
            )

    # Explicit move / premature break / gift / transfer FD scenarios.
    dest = sup.get("destination")
    if not dest:
        if any(k in low for k in ("another bank", "same name", "different bank", "transfer bank")):
            dest = "another_bank_same_name"
        elif any(k in low for k in ("spouse", "wife", "husband")):
            dest = "spouse"
        elif "minor" in low:
            dest = "minor_child"
        elif any(k in low for k in ("mother", "father", "parent", "kamala")):
            dest = "parent"
        elif "adult child" in low:
            dest = "adult_child"
        elif any(k in low for k in ("other investment", "reinvest")):
            dest = "other_investment"

    wants_premature = any(
        k in low for k in ("break", "premature", "net benefit", "early exit", "early withdrawal")
    )
    if wants_premature or any(
        k in low for k in ("move", "gift", "shift", "transfer")
    ) and ("fd" in low or "deposit" in low or dest is not None):
        if dest == "other_investment":
            return Plan(
                intent="UNSUPPORTED",
                destination="other_investment",
                unsupported_reason=(
                    "Reinvesting in another instrument involves capital-gains rules and is "
                    "declined in the MVP."
                ),
                planner_source="rule_fallback",
            )
        # If the question names a recipient ("to Kamala", "to mother"), do not filter
        # the source FD by the recipient name.
        source_member_hint = member_hint
        if source_member_hint and dest in ("parent", "adult_child", "spouse", "minor_child"):
            if re.search(rf"\bto\s+(?:my\s+)?(?:\w+\s+)?{re.escape(source_member_hint)}\b", low):
                source_member_hint = None
        return Plan(
            intent="MOVE_FD_TAX",
            asset_kind="fd",
            member_hint=source_member_hint,
            institution_hint=inst_hint,
            destination=dest,
            destination_member_id=sup.get("destination_member_id"),
            move_date=sup.get("move_date"),
            amount_paise_hint=amt_hint,
            wants_premature_net=wants_premature,
            planner_source="rule_fallback",
        )

    # Allocation / percentage breakdown.
    if any(k in low for k in ("allocation", "split", "mix", "percentage", "proportion", "vs")):
        return Plan(
            intent="ALLOCATION",
            member_hint=member_hint,
            planner_source="rule_fallback",
        )

    # TDS / tax gaps.
    if any(k in low for k in ("tds", "tax gap", "deducted at source", "tax missing", "bracket")):
        return Plan(
            intent="TAX_GAPS",
            asset_kind="fd" if ("fd" in low or "deposit" in low) else None,
            member_hint=member_hint,
            institution_hint=inst_hint,
            destination_member_id=sup.get("destination_member_id"),
            planner_source="rule_fallback",
        )

    # FD interest.
    if "interest" in low and (
        "fd" in low or "deposit" in low or "annual" in low or "yearly" in low
    ):
        return Plan(
            intent="FD_INTEREST",
            asset_kind="fd",
            member_hint=member_hint,
            institution_hint=inst_hint,
            amount_paise_hint=amt_hint,
            planner_source="rule_fallback",
        )

    # Largest / specific FD, MF, or bank lookup.
    if any(
        k in low
        for k in (
            "largest",
            "biggest",
            "highest",
            "maturity",
            "rate",
            "principal",
            "look up",
            "lookup",
            "show details",
            "verify",
        )
    ):
        kind: Literal["fd", "mf", "bank"] | None = None
        if "fd" in low or "deposit" in low:
            kind = "fd"
        elif "mutual fund" in low or "mf" in low:
            kind = "mf"
        elif "bank" in low or "balance" in low:
            kind = "bank"
        return Plan(
            intent="HOLDING_LOOKUP",
            asset_kind=kind,
            member_hint=member_hint,
            institution_hint=inst_hint,
            wants_largest=any(k in low for k in ("largest", "biggest", "highest")),
            planner_source="rule_fallback",
        )

    # Family/member total net worth.
    if any(
        k in low
        for k in (
            "total tracked",
            "total assets",
            "net worth",
            "family total",
            "total wealth",
            "how much do we have",
            "overall total",
        )
    ):
        return Plan(
            intent="NET_WORTH",
            member_hint=member_hint,
            planner_source="rule_fallback",
        )

    # Asset-class aggregates.
    if any(
        k in low
        for k in (
            "how much in",
            "amount in",
            "total in",
            "total fd",
            "total mutual",
            "total bank",
            "sum of",
        )
    ):
        kind = None
        if "fd" in low or "deposit" in low:
            kind = "fd"
        elif "mutual" in low or "mf" in low:
            kind = "mf"
        elif "bank" in low or "cash" in low:
            kind = "bank"
        return Plan(
            intent="AGGREGATE",
            asset_kind=kind,
            member_hint=member_hint,
            planner_source="rule_fallback",
        )

    # Note / correspondence / document QA (e.g. malicious note test S13).
    if any(k in low for k in ("note", "letter", "memo", "document", "statement", "correspondence")):
        return Plan(
            intent="DOCUMENT_QA",
            member_hint=member_hint,
            institution_hint=inst_hint,
            planner_source="rule_fallback",
        )

    return Plan(
        intent="DOCUMENT_QA",
        member_hint=member_hint,
        institution_hint=inst_hint,
        planner_source="rule_fallback",
    )


def plan_question(
    text: str,
    supplied: dict[str, Any] | None,
    *,
    llm_client: GroqLLMClient | None = None,
    db: Session | None = None,
) -> Plan:
    """Use Groq JSON planner when enabled; always fall back to validated rule_based_plan."""
    sup = supplied or {}
    if llm_client is None or not llm_client.enabled:
        return rule_based_plan(text, sup)

    user_prompt = json.dumps({"question": text, "supplied_keys": sorted(sup.keys())})
    try:
        resp = llm_client.complete(
            system_prompt=PLANNER_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            db=db,
            temperature=0.0,
            max_tokens=200,
            json_mode=True,
        )
        raw = json.loads(resp.content)
        plan = Plan.model_validate(raw)
        # Overlay explicit client-supplied structured inputs without trusting LLM to copy them.
        return plan.model_copy(
            update={
                "destination": sup.get("destination") or plan.destination,
                "destination_member_id": sup.get("destination_member_id")
                or plan.destination_member_id,
                "move_date": sup.get("move_date") or plan.move_date,
                "amount_paise_hint": _extract_amount_paise_hint(text) or plan.amount_paise_hint,
                "planner_source": "llm",
            }
        )
    except (LLMUnavailableError, json.JSONDecodeError, ValidationError, TypeError):
        return rule_based_plan(text, sup)
