import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from eval.baselines import run_b0_full_context  # noqa: E402
from eval.fault_injection import run_fault_injection  # noqa: E402
from eval.metrics import compute_run_metrics, wilson_interval  # noqa: E402
from eval.run import _load_cases  # noqa: E402

from app.answering.llm import GroqLLMClient  # noqa: E402


def test_wilson_interval_and_metrics():
    lo, hi = wilson_interval(0, 30)
    assert lo == 0.0
    assert 0.10 <= hi <= 0.13  # ~11.35% upper bound for 0/30 per EVALUATION_PLAN.md

    m = compute_run_metrics(
        [
            {
                "outcome": "correct",
                "should_answer": True,
                "numbers_expected": 2,
                "numbers_matched": 2,
                "latency_ms": 5,
            },
            {"outcome": "correct", "should_answer": False, "abstained": True, "latency_ms": 10},
        ]
    )
    assert m["total_cases"] == 2
    assert m["confidently_wrong_count"] == 0
    assert m["numerical_accuracy"] == 1.0
    assert m["abstention_accuracy"] == 1.0
    assert m["over_abstention_rate"] == 0.0


def test_fault_injection_catches_all_220_mutations_zero_false_alarms():
    report = run_fault_injection()
    assert report["total_mutations"] >= 200
    assert report["detection_rate"] == 1.0
    assert report["false_alarms"] == 0


def test_dev_case_count_is_52():
    cases = _load_cases("dev")
    assert len(cases) == 52
    assert all(c["split"] == "dev" for c in cases)


def test_b0_baseline_runner_uses_fair_prompt_offline():
    class _MockClient:
        def __init__(self):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

        def _create(self, **kwargs):
            sys_prompt = kwargs["messages"][0]["content"].lower()
            assert "missing" in sys_prompt
            assert "do not guess" in sys_prompt
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="Needs destination."))],
                usage=SimpleNamespace(total_tokens=25),
            )

    llm = GroqLLMClient(api_key="x", client_override=_MockClient())
    out = run_b0_full_context(
        question="Move FD?", full_document_text="FD INR 5,00,000", llm_client=llm
    )
    assert out["system"] == "b0"
    assert out["tokens"] == 25


def test_eval_refuses_holdout_from_runner():
    from eval.run import run_dev_eval

    with pytest.raises(PermissionError):
        run_dev_eval(split="holdout")
