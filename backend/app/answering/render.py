"""Renderer substituting verified symbolic placeholders with code-formatted values."""

from __future__ import annotations

import re
from dataclasses import dataclass

PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")


@dataclass(frozen=True)
class FactRef:
    id: str
    label: str
    kind: str  # money | percent | rate | date | section | text
    formatted: str
    raw_paise: int | None = None
    in_scope: bool = True


def render_placeholders(draft: str, facts: dict[str, FactRef]) -> str:
    """Replace every {{id}} placeholder with its exact code-formatted string."""

    def _sub(match: re.Match[str]) -> str:
        fid = match.group(1)
        if fid not in facts:
            raise KeyError(f"Unknown placeholder '{fid}'")
        return facts[fid].formatted

    return PLACEHOLDER_RE.sub(_sub, draft)
