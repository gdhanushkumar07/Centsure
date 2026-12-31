import csv
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
CSV_PATH = REPO_ROOT / "eval" / "expected_values.csv"
FAMILIES_PATH = REPO_ROOT / "data" / "families.yaml"


def _load_rows() -> list[dict[str, str]]:
    with CSV_PATH.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_expected_values_csv_arithmetic_rows_match_families():
    rows = {r["case_id"]: r for r in _load_rows()}
    data = yaml.safe_load(FAMILIES_PATH.read_text(encoding="utf-8"))
    mehta = next(f for f in data["families"] if f["id"] == "fam_mehta")

    fd_total = sum(fd["principal_paise"] for fd in mehta["fixed_deposits"])
    mf_total = sum(mf["market_value_paise"] for mf in mehta["mf_holdings"])
    bank_total = sum(acct["closing_balance_paise"] for acct in mehta["bank_accounts"])
    grand_total = fd_total + mf_total + bank_total

    assert int(rows["S01"]["expected_value"]) == grand_total
    assert int(rows["S02"]["expected_value"]) == fd_total
    assert int(rows["S03"]["expected_value"]) == max(
        fd["principal_paise"] for fd in mehta["fixed_deposits"]
    )
    assert int(rows["S04"]["expected_value"]) == 3_550_000
    assert int(rows["S16a"]["expected_value"]) == 5_520_000
    assert int(rows["S17"]["expected_value"]) == 9_120_000 + 3_550_000
    assert int(rows["S15"]["expected_value"]) == 120_000_000


def test_tax_rows_explicitly_marked_for_owner_verification():
    rows = {r["case_id"]: r for r in _load_rows()}
    for cid in ("S06a", "S06b", "S07", "S08", "S16b", "U01", "U02", "U03", "U04"):
        assert rows[cid]["verification_status"] == "requires_owner_tax_rule_verification"
