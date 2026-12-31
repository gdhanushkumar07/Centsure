"""Deterministic answer verifier implementing checks V1–V9 (ARCHITECTURE.md §6)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from app.answering.render import PLACEHOLDER_RE, FactRef

CITATION_RE = re.compile(r"\[\s*([A-Za-z0-9_]+)\s*\]")
QUOTE_RE = re.compile(r'"([^"]{6,})"')

SPELLED_AMOUNT_RE = re.compile(
    r"\b("
    r"lakh|lakhs|lac|lacs|crore|crores|percent|percentage|per cent|rupee|rupees|paise|"
    r"zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
    r"fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|"
    r"sixty|seventy|eighty|ninety|hundred|thousand|million|billion|half|quarter|double|twice"
    r")\b",
    re.IGNORECASE,
)

SECTION_OR_DATE_RE = re.compile(
    r"("
    r"\b(?:section|sec\.?|s\.)\s*[A-Za-z0-9()]+|"
    r"\b(?:87A|115BAC|80C|80D|80TT[AB]|194A|288[AB])\b|"
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b"
    r")",
    re.IGNORECASE,
)

ADVICE_RE = re.compile(
    r"\b("
    r"you should invest|should invest|should buy|must buy|guaranteed|risk-free|"
    r"sure return|recommend buying|we recommend|best investment|definitely move"
    r")\b",
    re.IGNORECASE,
)

POSITIVE_SAVING_RE = re.compile(
    r"\b(lower tax|could lower|tax saving|save tax|saves|saving of|reduces tax|reduced by)\b",
    re.IGNORECASE,
)
NO_SAVING_RE = re.compile(
    r"\b(no tax saving|no saving|no income-tax change|no change in income tax|unchanged)\b",
    re.IGNORECASE,
)
COST_MORE_RE = re.compile(
    r"\b(costs? more|higher tax|increases? tax|extra tax)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CheckResult:
    id: str
    passed: bool
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "passed": self.passed, "detail": self.detail}


@dataclass(frozen=True)
class VerificationReport:
    passed: bool
    checks: tuple[CheckResult, ...]
    adjusted_status: str

    def failed_ids(self) -> list[str]:
        return [c.id for c in self.checks if not c.passed]


def _strip_tokens(draft: str) -> str:
    without_ph = PLACEHOLDER_RE.sub(" ", draft)
    return CITATION_RE.sub(" ", without_ph)


def _has_unicode_digit(text: str) -> str | None:
    for ch in text:
        if unicodedata.category(ch) == "Nd":
            return ch
    return None


def verify_draft(
    draft: str,
    *,
    facts: dict[str, FactRef],
    citation_ids: set[str],
    cited_chunk_texts: list[str] | None = None,
    allowed_source_ids: set[str] | None = None,
    used_source_ids: set[str] | None = None,
    current_status: str = "VERIFIED",
    primary_delta_paise: int | None = None,
    has_open_conflict: bool = False,
    uses_unreviewed_or_stated: bool = False,
) -> VerificationReport:
    """Run all 9 trust-layer checks on an unrendered LLM prose draft."""
    checks: list[CheckResult] = []
    stripped = _strip_tokens(draft)

    # V1: No Unicode digits outside placeholders and citations.
    bad_digit = _has_unicode_digit(stripped)
    checks.append(
        CheckResult(
            "V1",
            bad_digit is None,
            f"Found digit '{bad_digit}' outside placeholder." if bad_digit else "",
        )
    )

    # V2: No spelled-out amounts or number words.
    m_v2 = SPELLED_AMOUNT_RE.search(stripped)
    checks.append(
        CheckResult(
            "V2",
            m_v2 is None,
            f"Found spelled amount/number word '{m_v2.group(0)}'." if m_v2 else "",
        )
    )

    # V3: Every placeholder and citation marker exists.
    unknown_ph = [m.group(1) for m in PLACEHOLDER_RE.finditer(draft) if m.group(1) not in facts]
    unknown_cit = [
        m.group(1) for m in CITATION_RE.finditer(draft) if m.group(1) not in citation_ids
    ]
    v3_ok = not unknown_ph and not unknown_cit
    checks.append(
        CheckResult(
            "V3",
            v3_ok,
            ""
            if v3_ok
            else f"Unknown placeholders={unknown_ph}, unknown citations={unknown_cit}",
        )
    )

    # V4: Section numbers and dates only by reference.
    m_v4 = SECTION_OR_DATE_RE.search(stripped)
    checks.append(
        CheckResult(
            "V4",
            m_v4 is None,
            f"Found raw section/date reference '{m_v4.group(0)}'." if m_v4 else "",
        )
    )

    # V5: Polarity check against computed sign.
    v5_ok = True
    v5_detail = ""
    if primary_delta_paise is not None:
        says_no_saving = bool(NO_SAVING_RE.search(stripped))
        says_saving = bool(POSITIVE_SAVING_RE.search(stripped)) and not says_no_saving
        says_cost = bool(COST_MORE_RE.search(stripped))
        if primary_delta_paise > 0 and (says_cost or says_no_saving):
            v5_ok = False
            v5_detail = "Draft claims no saving or higher cost when delta is positive saving."
        elif primary_delta_paise == 0 and (says_saving or says_cost):
            v5_ok = False
            v5_detail = "Draft claims saving or extra cost when delta is zero."
        elif primary_delta_paise < 0 and (says_saving or says_no_saving):
            v5_ok = False
            v5_detail = "Draft claims saving or no change when delta is negative (costs more)."
    checks.append(CheckResult("V5", v5_ok, v5_detail))

    # V6: Quoted strings must appear verbatim in cited chunk text.
    quotes = QUOTE_RE.findall(draft)
    v6_ok = True
    v6_detail = ""
    if quotes:
        haystack = "\n".join(cited_chunk_texts or [])
        for q in quotes:
            if q not in haystack:
                v6_ok = False
                v6_detail = f"Quote not found verbatim in cited source: {q!r}"
                break
    checks.append(CheckResult("V6", v6_ok, v6_detail))

    # V7: Every source used is inside the caller's scope.
    v7_ok = True
    v7_detail = ""
    if allowed_source_ids is not None and used_source_ids is not None:
        out_of_scope = used_source_ids - allowed_source_ids
        if out_of_scope:
            v7_ok = False
            v7_detail = f"Out-of-scope sources referenced: {sorted(out_of_scope)}"
    if any(not ref.in_scope for ref in facts.values()):
        v7_ok = False
        v7_detail = "Out-of-scope fact reference supplied."
    checks.append(CheckResult("V7", v7_ok, v7_detail))

    # V8: No advice / recommendation / guarantee wording.
    m_v8 = ADVICE_RE.search(stripped)
    checks.append(
        CheckResult(
            "V8",
            m_v8 is None,
            f"Found disallowed advice phrase '{m_v8.group(0)}'." if m_v8 else "",
        )
    )

    # V9: Open conflict or unreviewed/user-stated field downgrades status.
    adjusted = current_status
    v9_detail = ""
    if has_open_conflict and current_status not in ("CONFLICT", "UNSUPPORTED", "NEEDS_INPUT"):
        adjusted = "CONFLICT"
        v9_detail = "Downgraded to CONFLICT because sources disagree."
    elif uses_unreviewed_or_stated and current_status == "VERIFIED":
        adjusted = "ESTIMATE"
        v9_detail = "Downgraded to ESTIMATE due to user-stated or unreviewed input."
    checks.append(CheckResult("V9", True, v9_detail))

    all_passed = all(c.passed for c in checks)
    return VerificationReport(passed=all_passed, checks=tuple(checks), adjusted_status=adjusted)
