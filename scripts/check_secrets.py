"""Lightweight secret scanner for CI and local pre-commit checks.

Checks tracked repository files (or explicit paths) for common credential
patterns and accidentally staged .env files. Never prints matched secret values.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("groq_api_key", re.compile(r"\bgsk_[A-Za-z0-9]{20,}\b")),
    ("openai_api_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("aws_access_key_id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b")),
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
]

FORBIDDEN_ENV_BASENAMES = {".env"}
ALLOWED_ENV_SUFFIXES = (".example",)
SKIP_PARTS = {".git", "node_modules", ".venv", "__pycache__", "dist"}
# Holdout cases are off-limits to agents (Rule 5).
SKIP_SUBPATHS = ("eval/cases/holdout",)


def _is_skipped(path: Path) -> bool:
    if any(part in SKIP_PARTS for part in path.parts):
        return True
    posix = path.as_posix()
    return any(sub in posix for sub in SKIP_SUBPATHS)


def scan_text(content: str, label: str) -> list[str]:
    findings: list[str] = []
    for line_no, line in enumerate(content.splitlines(), start=1):
        for rule_name, pattern in SECRET_PATTERNS:
            if pattern.search(line):
                findings.append(f"{label}:{line_no}: matched {rule_name}")
    return findings


def scan_path(path: Path) -> list[str]:
    if _is_skipped(path) or not path.is_file():
        return []
    name = path.name
    if name in FORBIDDEN_ENV_BASENAMES or (
        name.startswith(".env.") and not name.endswith(ALLOWED_ENV_SUFFIXES)
    ):
        return [f"{path.as_posix()}: forbidden environment file"]
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []
    return scan_text(text, path.as_posix())


def _git_tracked_files(repo_root: Path) -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=repo_root,
        capture_output=True,
        check=True,
    )
    raw = result.stdout.decode("utf-8", errors="ignore")
    return [repo_root / p for p in raw.split("\0") if p]


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    repo_root = Path.cwd()
    paths = [Path(a) for a in args] if args else _git_tracked_files(repo_root)

    findings: list[str] = []
    for path in paths:
        findings.extend(scan_path(path))

    if findings:
        print("Secret scan FAILED:", file=sys.stderr)
        for item in findings:
            print(f"  - {item}", file=sys.stderr)
        return 1

    print(f"Secret scan passed ({len(paths)} files checked).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
