from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.config import Config

from app.answering.llm import (
    GroqLLMClient,
    LLMUnavailableError,
    mask_sensitive_identifiers,
)
from app.db import create_db_engine, make_session_factory

BACKEND_ROOT = Path(__file__).resolve().parents[1]


class _FakeGroq:
    def __init__(self, fail_times: int = 0) -> None:
        self.calls: list[dict] = []
        self.fail_times = fail_times
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        assert kwargs.get("stream") is False
        if self.fail_times > 0:
            self.fail_times -= 1
            raise TimeoutError("simulated timeout")
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'))],
            usage=SimpleNamespace(total_tokens=42),
        )


def test_masks_account_and_folio_identifiers():
    masked = mask_sensitive_identifiers("FD XXXX-4410 in FOLIO-1102 ref 1234567890")
    assert "XXXX-4410" not in masked
    assert "FOLIO-1102" not in masked
    assert "1234567890" not in masked
    assert "[ACCT_REF]" in masked
    assert "[FOLIO_REF]" in masked
    assert "[NUM_MASKED]" in masked


def test_caches_response_retries_and_respects_disabled(tmp_path: Path):
    db_url = f"sqlite:///{tmp_path / 'llm.db'}"
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    sf = make_session_factory(create_db_engine(db_url))

    fake = _FakeGroq(fail_times=1)
    client = GroqLLMClient(api_key="test", model="openai/gpt-oss-120b", client_override=fake)

    with sf() as db:
        r1 = client.complete(
            system_prompt="sys", user_prompt="check XXXX-4410", db=db, json_mode=True
        )
        assert r1.cached is False
        assert r1.tokens == 42
        assert len(fake.calls) == 2  # 1 retry after timeout
        assert "XXXX-4410" not in fake.calls[-1]["messages"][1]["content"]

        # Second identical call hits SQLite cache without calling Groq again.
        r2 = client.complete(
            system_prompt="sys", user_prompt="check XXXX-4410", db=db, json_mode=True
        )
        assert r2.cached is True
        assert r2.content == '{"ok": true}'
        assert len(fake.calls) == 2

    disabled = GroqLLMClient(api_key="test", enabled=False)
    with pytest.raises(LLMUnavailableError):
        disabled.complete(system_prompt="sys", user_prompt="hi")
