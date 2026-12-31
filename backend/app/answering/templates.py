"""Deterministic template answers for every supported intent (LLM-free fallback)."""

from __future__ import annotations

from typing import Any

from app.answering.gate import RequiredInput
from app.engine.money import format_inr


def needs_input_answer(
    *,
    intent: str,
    headline: str,
    explanation: str,
    required_inputs: list[RequiredInput],
) -> dict[str, Any]:
    return {
        "status": "NEEDS_INPUT",
        "intent": intent,
        "headline": headline,
        "explanation": explanation,
        "required_inputs": [r.to_dict() for r in required_inputs],
        "calculation": [],
        "citations": [],
        "assumptions": [],
        "missing_information": [r.label for r in required_inputs],
        "conflicts": [],
        "checks": [],
        "degraded": False,
    }


def unsupported_answer(*, reason: str, intent: str = "UNSUPPORTED") -> dict[str, Any]:
    return {
        "status": "UNSUPPORTED",
        "intent": intent,
        "headline": "This question is outside what Centsure can calculate.",
        "explanation": reason,
        "required_inputs": [],
        "calculation": [],
        "citations": [],
        "assumptions": [],
        "missing_information": [],
        "conflicts": [],
        "checks": [],
        "degraded": False,
    }


def conflict_headline(entity_key: str, field_name: str, val_a: int, val_b: int) -> str:
    return (
        f"Conflicting values found for {field_name} on {entity_key}: "
        f"{format_inr(val_a)} vs {format_inr(val_b)}."
    )
