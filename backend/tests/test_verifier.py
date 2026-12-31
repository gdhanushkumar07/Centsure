from types import SimpleNamespace

from app.answering.llm import GroqLLMClient
from app.answering.render import FactRef, render_placeholders
from app.answering.verifier import verify_draft
from app.answering.writer import write_and_verify_explanation


def _facts() -> dict[str, FactRef]:
    return {
        "c1": FactRef("c1", "Full-year tax difference", "money", "₹9,230", raw_paise=923_000),
        "c2": FactRef("c2", "TY 2026-27 difference", "money", "₹2,307.50", raw_paise=230_750),
        "f1": FactRef("f1", "FD principal", "money", "₹5,00,000", raw_paise=50_000_000),
        "r1": FactRef("r1", "Clubbing section", "section", "s.99"),
    }


def test_v1_rejects_digits_outside_placeholders():
    rep = verify_draft(
        "Gifting saves ₹9,230 [f1].",
        facts=_facts(),
        citation_ids={"f1"},
    )
    assert rep.passed is False
    assert "V1" in rep.failed_ids()


def test_v2_rejects_spelled_amounts_and_number_words():
    rep = verify_draft(
        "This deposit is worth five lakh [f1].",
        facts=_facts(),
        citation_ids={"f1"},
    )
    assert rep.passed is False
    assert "V2" in rep.failed_ids()


def test_v3_rejects_unknown_placeholder_or_citation():
    rep = verify_draft(
        "Difference is {{missing_id}} [bad_cit].",
        facts=_facts(),
        citation_ids={"f1"},
    )
    assert rep.passed is False
    assert "V3" in rep.failed_ids()


def test_v4_rejects_raw_section_and_month_references():
    rep_sec = verify_draft(
        "Interest is clubbed back under s.64 [f1].",
        facts=_facts(),
        citation_ids={"f1"},
    )
    assert "V4" in rep_sec.failed_ids()

    rep_date = verify_draft(
        "Moving in January shifts interest [f1].",
        facts=_facts(),
        citation_ids={"f1"},
    )
    assert "V4" in rep_date.failed_ids()


def test_v5_polarity_check_matches_sign():
    # Positive saving claimed as "no tax saving" -> fails V5.
    rep_wrong = verify_draft(
        "There is no tax saving from this transfer [f1].",
        facts=_facts(),
        citation_ids={"f1"},
        primary_delta_paise=923_000,
    )
    assert "V5" in rep_wrong.failed_ids()

    # Zero saving claimed as "could lower tax" -> fails V5.
    rep_zero = verify_draft(
        "This move could lower tax by {{c1}} [f1].",
        facts=_facts(),
        citation_ids={"f1"},
        primary_delta_paise=0,
    )
    assert "V5" in rep_zero.failed_ids()


def test_v6_quoted_text_must_exist_verbatim_in_cited_chunk():
    rep_fail = verify_draft(
        'The receipt states "guaranteed bonus payout" [f1].',
        facts=_facts(),
        citation_ids={"f1"},
        cited_chunk_texts=["Simple quarterly interest payout."],
    )
    assert "V6" in rep_fail.failed_ids()

    rep_ok = verify_draft(
        'The receipt states "Simple quarterly interest payout." [f1].',
        facts=_facts(),
        citation_ids={"f1"},
        cited_chunk_texts=["Simple quarterly interest payout."],
    )
    assert rep_ok.passed is True


def test_v7_out_of_scope_source_rejected():
    rep = verify_draft(
        "Tax difference is {{c1}} [f1].",
        facts=_facts(),
        citation_ids={"f1"},
        allowed_source_ids={"doc_mehta"},
        used_source_ids={"doc_iyer"},
    )
    assert "V7" in rep.failed_ids()


def test_v8_rejects_advice_wording():
    rep = verify_draft(
        "You should invest for guaranteed benefit [f1].",
        facts=_facts(),
        citation_ids={"f1"},
    )
    assert "V8" in rep.failed_ids()


def test_v9_downgrades_status_for_conflict_and_user_stated():
    rep_conflict = verify_draft(
        "Difference is {{c1}} [f1].",
        facts=_facts(),
        citation_ids={"f1"},
        current_status="VERIFIED",
        has_open_conflict=True,
    )
    assert rep_conflict.adjusted_status == "CONFLICT"

    rep_stated = verify_draft(
        "Difference is {{c1}} [f1].",
        facts=_facts(),
        citation_ids={"f1"},
        current_status="VERIFIED",
        uses_unreviewed_or_stated=True,
    )
    assert rep_stated.adjusted_status == "ESTIMATE"


def test_writer_retries_once_and_falls_back_to_template_on_double_failure():
    class _AlwaysBadWriter:
        def __init__(self):
            self.calls = 0
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

        def _create(self, **kwargs):
            self.calls += 1
            # Ensure NO formatted rupee figures leak into writer prompt!
            prompt_text = kwargs["messages"][1]["content"]
            assert "9,230" not in prompt_text
            assert "5,00,000" not in prompt_text
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="Saves ₹9,999 [f1]."))],
                usage=SimpleNamespace(total_tokens=10),
            )

    bad = _AlwaysBadWriter()
    client = GroqLLMClient(api_key="x", client_override=bad)
    text, rep, degraded, tokens = write_and_verify_explanation(
        intent="MOVE_FD_TAX",
        facts=_facts(),
        citation_ids={"f1"},
        template_explanation="Template fallback explanation.",
        llm_client=client,
        primary_delta_paise=923_000,
    )
    assert bad.calls == 2
    assert text == "Template fallback explanation."
    assert degraded is True
    assert tokens == 20
    assert rep.passed is True

    # Valid placeholder-only draft passes and renders exact values.
    rendered = render_placeholders("Gifting this deposit could lower tax by {{c1}} [f1].", _facts())
    assert rendered == "Gifting this deposit could lower tax by ₹9,230 [f1]."
