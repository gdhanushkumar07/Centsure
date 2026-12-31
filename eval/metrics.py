"""Evaluation metrics with 95% Wilson score confidence intervals."""

from __future__ import annotations

import math
from typing import Any


def wilson_interval(
    successes: int, total: int, z: float = 1.959963984540054
) -> tuple[float, float]:
    """Return (lower, upper) 95% Wilson confidence interval for a proportion."""
    if total <= 0:
        return (0.0, 0.0)
    p = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p) + z2 / (4.0 * total)) / total)
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 2)


def compute_run_metrics(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute headline and diagnostic metrics matching EVALUATION_PLAN.md §3."""
    n = len(results)
    if n == 0:
        return {"total_cases": 0}

    answerable = [r for r in results if r.get("should_answer", True)]
    unanswerable = [r for r in results if not r.get("should_answer", True)]
    correct = sum(1 for r in results if r.get("outcome") == "correct")
    confidently_wrong = sum(1 for r in results if r.get("confidently_wrong", False))
    correct_abstentions = sum(
        1 for r in unanswerable if r.get("outcome") in ("correct", "correct_abstention")
    )
    over_abstentions = sum(1 for r in answerable if r.get("abstained", False))

    nums_expected = sum(int(r.get("numbers_expected", 0)) for r in answerable)
    nums_matched = sum(int(r.get("numbers_matched", 0)) for r in answerable)
    latencies = [float(r.get("latency_ms", 0)) for r in results]

    cw_lo, cw_hi = wilson_interval(confidently_wrong, n)
    acc_lo, acc_hi = wilson_interval(correct, n)

    return {
        "total_cases": n,
        "answerable_cases": len(answerable),
        "unanswerable_cases": len(unanswerable),
        "correct_cases": correct,
        "incorrect_cases": n - correct,
        "confidently_wrong_count": confidently_wrong,
        "confidently_wrong_rate": round(confidently_wrong / n, 4),
        "confidently_wrong_wilson_95": [cw_lo, cw_hi],
        "answer_correctness": round(correct / n, 4),
        "answer_correctness_wilson_95": [acc_lo, acc_hi],
        "numerical_accuracy": round(nums_matched / nums_expected, 4) if nums_expected else None,
        "numbers_matched": nums_matched,
        "numbers_expected": nums_expected,
        "abstention_accuracy": (
            round(correct_abstentions / len(unanswerable), 4) if unanswerable else None
        ),
        "correct_abstentions": correct_abstentions,
        "over_abstention_rate": (
            round(over_abstentions / len(answerable), 4) if answerable else None
        ),
        "over_abstentions": over_abstentions,
        "latency_p50_ms": percentile(latencies, 50),
        "latency_p95_ms": percentile(latencies, 95),
    }
