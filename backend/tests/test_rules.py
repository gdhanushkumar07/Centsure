from pathlib import Path

import pytest

from app.engine.rules import UnverifiedRuleError, inspect_rules_file, load_rules

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROD_RULES = BACKEND_ROOT / "rules" / "in" / "ty2026_27.yaml"
FIXTURE_RULES = BACKEND_ROOT / "tests" / "fixtures" / "ty2026_27_test_fixture.yaml"


def test_production_rules_have_empty_verified_by_and_are_refused():
    rs = load_rules(PROD_RULES)
    assert rs.tax_year == "2026-27"
    assert len(rs.rules) >= 6

    for rule_id, body in rs.rules.items():
        assert body["verified_by"] is None, f"{rule_id} must stay unverified in repo"
        with pytest.raises(UnverifiedRuleError, match=rule_id):
            rs.require(rule_id)

    info = inspect_rules_file(PROD_RULES)
    assert info["status"] == "present_unverified"
    assert info["verified"] is False
    assert info["verified_rules"] == 0
    assert info["total_rules"] == len(rs.rules)


def test_fixture_rules_blocked_without_explicit_flag():
    with pytest.raises(UnverifiedRuleError, match="test fixture"):
        load_rules(FIXTURE_RULES)

    rs = load_rules(FIXTURE_RULES, allow_test_fixture=True)
    assert rs.is_test_fixture is True
    assert rs.require("new_regime_slabs")["section"] == "202"
    with pytest.raises(UnverifiedRuleError, match="not found"):
        rs.require("nonexistent_rule")


def test_rule_with_test_fixture_verifier_blocked_when_flag_false():
    rs = load_rules(FIXTURE_RULES, allow_test_fixture=True)
    # Simulate production ruleset carrying a test verifier marker.
    prod_like = type(rs)(
        tax_year=rs.tax_year,
        act=rs.act,
        rules_version=rs.rules_version,
        rules=rs.rules,
        is_test_fixture=False,
        allow_test_fixture=False,
    )
    with pytest.raises(UnverifiedRuleError, match="blocked in production"):
        prod_like.require("new_regime_slabs")


def test_inspect_rules_does_not_count_test_fixture_as_verified():
    info = inspect_rules_file(FIXTURE_RULES)
    assert info["verified"] is False
    assert info["verified_rules"] == 0
