"""Non-streaming Groq LLM client with SQLite cache, masking, timeout, and backoff."""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.models import LLMCache, utc_now

MASK_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bXXXX-\d{4}\b", re.IGNORECASE), "[ACCT_REF]"),
    (re.compile(r"\bFOLIO-\d{4,}\b", re.IGNORECASE), "[FOLIO_REF]"),
    (re.compile(r"\bEMP-[A-Z0-9-]+\b", re.IGNORECASE), "[EMP_REF]"),
    (re.compile(r"\b\d{8,}\b"), "[NUM_MASKED]"),
]


class LLMUnavailableError(RuntimeError):
    """Raised when the LLM is disabled, unconfigured, or fails after retries."""


@dataclass(frozen=True)
class LLMResponse:
    content: str
    tokens: int
    cached: bool
    model: str


def mask_sensitive_identifiers(text: str) -> str:
    """Mask account, folio, employee IDs, and long digit strings before third-party LLM calls."""
    out = text
    for pattern, replacement in MASK_PATTERNS:
        out = pattern.sub(replacement, out)
    return out


def build_cache_key(
    *,
    model: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float,
    json_mode: bool,
) -> str:
    payload = json.dumps(
        {
            "model": model,
            "system": system_prompt,
            "user": user_prompt,
            "temperature": temperature,
            "json_mode": json_mode,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class GroqLLMClient:
    """Synchronous non-streaming Groq client (Decision D5 & D8)."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "openai/gpt-oss-120b",
        enabled: bool = True,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
        client_override: Any = None,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.enabled = enabled
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self._client = client_override

    def _get_client(self):
        if self._client is None:
            from groq import Groq

            self._client = Groq(api_key=self.api_key, timeout=self.timeout_seconds)
        return self._client

    def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        db: Session | None = None,
        temperature: float = 0.0,
        max_tokens: int = 500,
        json_mode: bool = False,
    ) -> LLMResponse:
        if not self.enabled:
            raise LLMUnavailableError("LLM is disabled (LLM_ENABLED=false).")
        if not self.api_key and self._client is None:
            raise LLMUnavailableError("GROQ_API_KEY is not configured.")

        masked_sys = mask_sensitive_identifiers(system_prompt)
        masked_user = mask_sensitive_identifiers(user_prompt)
        cache_key = build_cache_key(
            model=self.model,
            system_prompt=masked_sys,
            user_prompt=masked_user,
            temperature=temperature,
            json_mode=json_mode,
        )

        if db is not None:
            cached_row = db.get(LLMCache, cache_key)
            if cached_row is not None:
                data = json.loads(cached_row.response_json)
                return LLMResponse(
                    content=str(data["content"]),
                    tokens=int(cached_row.tokens or 0),
                    cached=True,
                    model=cached_row.model,
                )

        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": masked_sys},
                {"role": "user", "content": masked_user},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                resp = self._get_client().chat.completions.create(**kwargs)
                content = resp.choices[0].message.content or ""
                usage = getattr(resp, "usage", None)
                total_tokens = int(getattr(usage, "total_tokens", 0) or 0)
                if db is not None:
                    db.merge(
                        LLMCache(
                            cache_key=cache_key,
                            model=self.model,
                            response_json=json.dumps({"content": content}),
                            tokens=total_tokens,
                            created_at=utc_now(),
                        )
                    )
                    db.commit()
                return LLMResponse(
                    content=content,
                    tokens=total_tokens,
                    cached=False,
                    model=self.model,
                )
            except Exception as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(0.05 * (2**attempt))

        raise LLMUnavailableError(f"Groq call failed after retries: {last_exc.__class__.__name__}")
