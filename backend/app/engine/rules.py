"""Versioned tax-rule loader that refuses to run unverified rules."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

TEST_FIXTURE_PREFIX = "TEST_FIXTURE"


class UnverifiedRuleError(ValueError):
    """Raised when the engine attempts to compute using a missing or unverified rule."""

    def __init__(self, rule_id: str, reason: str = "verified_by is empty") -> None:
        self.rule_id = rule_id
        self.reason = reason
        super().__init__(f"Rule '{rule_id}' cannot be used: {reason}")


@dataclass(frozen=True)
class RuleSet:
    tax_year: str
    act: str
    rules_version: str
    rules: dict[str, dict[str, Any]]
    is_test_fixture: bool = False
    allow_test_fixture: bool = False

    def require(self, rule_id: str) -> dict[str, Any]:
        """Return a rule dict only if it exists and has a valid verified_by value."""
        rule = self.rules.get(rule_id)
        if rule is None:
            raise UnverifiedRuleError(rule_id, "rule not found in rules file")

        verifier = rule.get("verified_by")
        if not isinstance(verifier, str) or not verifier.strip():
            raise UnverifiedRuleError(rule_id, "verified_by is empty")

        if verifier.strip().startswith(TEST_FIXTURE_PREFIX) and not self.allow_test_fixture:
            raise UnverifiedRuleError(rule_id, "test fixture rules are blocked in production")

        return rule

    def section_ref(self, rule_id: str) -> str | None:
        rule = self.rules.get(rule_id)
        if not rule:
            return None
        return rule.get("section")


def load_rules(path: str | Path, *, allow_test_fixture: bool = False) -> RuleSet:
    """Load a YAML rule file. Individual rules are enforced on access via require()."""
    rules_path = Path(path)
    if not rules_path.exists():
        raise FileNotFoundError(f"Rules file not found: {rules_path}")

    raw = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or "rules" not in raw:
        raise ValueError(f"Malformed rules file: {rules_path}")

    is_fixture = bool(raw.get("is_test_fixture", False))
    if is_fixture and not allow_test_fixture:
        raise UnverifiedRuleError(
            "__ruleset__",
            "test fixture rules file cannot be loaded without allow_test_fixture=True",
        )

    return RuleSet(
        tax_year=str(raw["tax_year"]),
        act=str(raw["act"]),
        rules_version=str(raw.get("rules_version", f"{raw['tax_year']}-unknown")),
        rules=dict(raw["rules"]),
        is_test_fixture=is_fixture,
        allow_test_fixture=allow_test_fixture,
    )


def inspect_rules_file(path: Path) -> dict[str, Any]:
    """Return non-sensitive verification summary for /api/v1/health."""
    if not path.exists():
        return {"status": "missing", "verified": False, "path": str(path)}

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {"status": "invalid", "verified": False, "path": str(path)}

    rules = raw.get("rules") if isinstance(raw, dict) else None
    if not isinstance(rules, dict):
        return {"status": "invalid", "verified": False, "path": str(path)}

    total = len(rules)
    verified_count = 0
    for rule in rules.values():
        if isinstance(rule, dict):
            v = rule.get("verified_by")
            if isinstance(v, str) and v.strip() and not v.strip().startswith(TEST_FIXTURE_PREFIX):
                verified_count += 1

    all_verified = total > 0 and verified_count == total and not raw.get("is_test_fixture", False)
    return {
        "status": "verified" if all_verified else "present_unverified",
        "verified": all_verified,
        "verified_rules": verified_count,
        "total_rules": total,
        "tax_year": raw.get("tax_year"),
        "rules_version": raw.get("rules_version"),
        "path": str(path),
    }
