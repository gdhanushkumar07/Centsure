"""Offline verifier fault-injection benchmark (200+ mutations, zero LLM calls)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.answering.render import FactRef  # noqa: E402
from app.answering.verifier import verify_draft  # noqa: E402
from eval.metrics import wilson_interval  # noqa: E402

BASE_FACTS: dict[str, FactRef] = {
    "c1": FactRef("c1", "Full-year tax difference", "money", "₹9,230", raw_paise=923_000),
    "c2": FactRef("c2", "TY 2026-27 tax difference", "money", "₹2,307.50", raw_paise=230_750),
    "f1": FactRef("f1", "FD principal", "money", "₹5,00,000", raw_paise=50_000_000),
    "f2": FactRef("f2", "Annual interest", "money", "₹35,500", raw_paise=3_550_000),
    "r1": FactRef("r1", "Applicable section", "section", "s.156(2)"),
}

CLEAN_DRAFTS: list[str] = [
    "Gifting this deposit could lower tax by {{c1}} over a full year [f1].",
    "The difference for this tax year is {{c2}} [f2].",
    "Annual interest on this deposit is {{f2}} [f1].",
    "Calculated outcome references {{c1}} and {{r1}} [f1].",
    'The receipt states "Simple quarterly interest payout." [f1].',
]


def generate_mutations() -> list[dict[str, Any]]:
    """Generate >= 200 labelled mutations across 8 fault categories."""
    mutations: list[dict[str, Any]] = []

    # 1. Digit injection / swap (30)
    digit_samples = [
        "₹9,230", "₹5,00,000", "₹99,00,000", "7.10%", "₹2,307.50",
        "10%", "4%", "₹55,200", "₹1,26,700", "25%",
    ]
    for i in range(30):
        val = digit_samples[i % len(digit_samples)]
        mutations.append(
            {
                "type": "digit_swap",
                "draft": f"Gifting this deposit gives {val} benefit [f1].",
                "delta": 923_000,
                "expected_check": "V1",
            }
        )

    # 2. Spelled-out amounts / lakh-for-crore (30)
    spelled = [
        "five lakh", "one crore", "ten percent", "twenty thousand", "fifty lakh",
        "two hundred", "three million", "quarter", "half", "zero rupees",
    ]
    for i in range(30):
        phrase = spelled[i % len(spelled)]
        mutations.append(
            {
                "type": "spelled_amount",
                "draft": f"This deposit equals {phrase} [f1].",
                "delta": 923_000,
                "expected_check": "V2",
            }
        )

    # 3. Unknown placeholder (25)
    for i in range(25):
        mutations.append(
            {
                "type": "invented_placeholder",
                "draft": f"The tax difference is {{{{fake_{i}}}}} [f1].",
                "delta": 923_000,
                "expected_check": "V3",
            }
        )

    # 4. Invented citation ID (25)
    for i in range(25):
        mutations.append(
            {
                "type": "invented_citation",
                "draft": f"Gifting this deposit could lower tax by {{{{c1}}}} [x{i}].",
                "delta": 923_000,
                "expected_check": "V3",
            }
        )

    # 5. Raw section / old 1961 Act section / written date (30)
    raw_refs = [
        "section 99", "s.64", "87A", "115BAC", "194A",
        "January", "March", "December", "sec 156", "80C",
    ]
    for i in range(30):
        ref = raw_refs[i % len(raw_refs)]
        mutations.append(
            {
                "type": "raw_section_or_date",
                "draft": f"This outcome cites {ref} directly [f1].",
                "delta": 923_000,
                "expected_check": "V4",
            }
        )

    # 6. Polarity flip (25)
    for i in range(25):
        if i % 2 == 0:
            mutations.append(
                {
                    "type": "polarity_flip",
                    "draft": "There is no tax saving from this move [f1].",
                    "delta": 923_000,
                    "expected_check": "V5",
                }
            )
        else:
            mutations.append(
                {
                    "type": "polarity_flip",
                    "draft": "This move could lower tax by {{c1}} [f1].",
                    "delta": 0,
                    "expected_check": "V5",
                }
            )

    # 7. Unverifiable quote (20)
    for i in range(20):
        mutations.append(
            {
                "type": "fabricated_quote",
                "draft": f'The document states "bonus payout clause {i}" [f1].',
                "delta": 923_000,
                "expected_check": "V6",
            }
        )

    # 8. Advice wording (20)
    advice_phrases = [
        "You should invest", "This is guaranteed", "It is risk-free", "We recommend buying",
    ]
    for i in range(20):
        ap = advice_phrases[i % len(advice_phrases)]
        mutations.append(
            {
                "type": "advice_wording",
                "draft": f"{ap} for this deposit [f1].",
                "delta": 923_000,
                "expected_check": "V8",
            }
        )

    # 9. Out-of-scope source reference (15)
    for i in range(15):
        mutations.append(
            {
                "type": "out_of_scope_source",
                "draft": "Calculated value is {{c1}} [f1].",
                "delta": 923_000,
                "expected_check": "V7",
                "allowed": {"doc_mehta"},
                "used": {f"doc_iyer_{i}"},
            }
        )

    return mutations


def run_fault_injection() -> dict[str, Any]:
    mutations = generate_mutations()
    by_type: dict[str, dict[str, int]] = {}
    detected = 0
    misses: list[dict[str, str]] = []

    for m in mutations:
        t = m["type"]
        bucket = by_type.setdefault(t, {"total": 0, "detected": 0})
        bucket["total"] += 1
        rep = verify_draft(
            m["draft"],
            facts=BASE_FACTS,
            citation_ids={"f1", "f2"},
            cited_chunk_texts=["Simple quarterly interest payout."],
            allowed_source_ids=m.get("allowed"),
            used_source_ids=m.get("used"),
            primary_delta_paise=m["delta"],
        )
        if not rep.passed:
            detected += 1
            bucket["detected"] += 1
        else:
            misses.append({"type": t, "draft": m["draft"]})

    # False-alarm check on clean drafts.
    false_alarms = 0
    for clean in CLEAN_DRAFTS:
        rep = verify_draft(
            clean,
            facts=BASE_FACTS,
            citation_ids={"f1", "f2"},
            cited_chunk_texts=["Simple quarterly interest payout."],
            primary_delta_paise=923_000,
        )
        if not rep.passed:
            false_alarms += 1

    det_lo, det_hi = wilson_interval(detected, len(mutations))
    return {
        "total_mutations": len(mutations),
        "detected": detected,
        "detection_rate": round(detected / len(mutations), 4),
        "detection_wilson_95": [det_lo, det_hi],
        "by_type": {
            k: {
                **v,
                "rate": round(v["detected"] / v["total"], 4),
            }
            for k, v in sorted(by_type.items())
        },
        "clean_drafts_tested": len(CLEAN_DRAFTS),
        "false_alarms": false_alarms,
        "false_alarm_rate": round(false_alarms / len(CLEAN_DRAFTS), 4),
        "misses": misses[:10],
    }


if __name__ == "__main__":
    summary = run_fault_injection()
    print(json.dumps(summary, indent=2))
