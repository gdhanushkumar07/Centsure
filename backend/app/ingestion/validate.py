"""Deterministic field and cross-row validators for extracted staging records."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date

from app.ingestion.parsers.base import ParsedRecord

MAX_RATE_BPS = 1500  # 15.00%
POSITIVE_PAISE_FIELDS = {
    "principal_paise",
    "market_value_paise",
    "closing_balance_paise",
    "salary_gross_paise",
    "printed_total_paise",
}
RATE_BPS_FIELDS = {"rate_bps", "premature_penalty_bps", "held_period_rate_bps"}


@dataclass
class FieldValidation:
    status: str = "passed"  # passed | warning | error
    messages: list[str] = field(default_factory=list)

    def add(self, severity: str, message: str) -> None:
        self.messages.append(message)
        if severity == "error":
            self.status = "error"
        elif severity == "warning" and self.status != "error":
            self.status = "warning"

    @property
    def messages_json(self) -> str:
        return json.dumps(self.messages)


def resolve_member_id(holder_name: str | None, members: dict[str, str]) -> str | None:
    """Match holder_name against {display_name_lower: member_id} (exact or unique first)."""
    if not holder_name:
        return None
    norm = holder_name.strip().lower()
    if norm in members:
        return members[norm]
    matches = [mid for name, mid in members.items() if name.split()[0] == norm]
    if len(matches) == 1:
        return matches[0]
    return None


def validate_field_value(
    name: str, value_type: str, normalized_value: str | None
) -> FieldValidation:
    res = FieldValidation()
    if normalized_value is None or not normalized_value.strip():
        if name == "held_period_rate_bps":
            res.add("warning", "Held-period rate is not specified on receipt.")
        elif name in ("debit_paise", "credit_paise"):
            return res
        else:
            res.add("warning", f"Field '{name}' is empty.")
        return res

    if name in RATE_BPS_FIELDS:
        try:
            bps = int(normalized_value)
        except ValueError:
            res.add("error", f"Rate '{normalized_value}' is not valid basis points.")
            return res
        if bps < 0 or bps > MAX_RATE_BPS:
            res.add(
                "error",
                f"Interest rate {bps / 100:.2f}% is outside the valid 0–15% range.",
            )

    if name in POSITIVE_PAISE_FIELDS:
        try:
            paise = int(normalized_value)
        except ValueError:
            res.add("error", f"Amount '{normalized_value}' is not valid integer paise.")
            return res
        if paise <= 0:
            res.add("error", f"Amount for '{name}' must be positive.")

    if value_type == "date":
        try:
            date.fromisoformat(normalized_value)
        except ValueError:
            res.add("error", f"Invalid ISO date '{normalized_value}'.")

    return res


def validate_records(
    records: list[ParsedRecord],
    family_members_by_name: dict[str, str],
) -> tuple[list[dict[str, FieldValidation]], list[str]]:
    """Validate every field and cross-row invariant across a document's parsed records."""
    per_record: list[dict[str, FieldValidation]] = []
    doc_messages: list[str] = []

    for rec in records:
        fvals: dict[str, FieldValidation] = {}
        raw_map = {f.name: f.normalized_value for f in rec.fields}
        for f in rec.fields:
            fvals[f.name] = validate_field_value(f.name, f.value_type, f.normalized_value)

        # Holder must match a known family member when present.
        if rec.member_name is not None:
            matched_id = resolve_member_id(rec.member_name, family_members_by_name)
            if matched_id is None:
                target = "holder_name" if "holder_name" in fvals else "member_name"
                if target in fvals:
                    fvals[target].add(
                        "error",
                        f"Holder '{rec.member_name}' does not match any member of this family.",
                    )
                else:
                    doc_messages.append(
                        f"Holder '{rec.member_name}' does not match any member of this family."
                    )

        # FD maturity date must follow start date.
        if rec.record_type == "fd":
            start_s = raw_map.get("start_date")
            mat_s = raw_map.get("maturity_date")
            if start_s and mat_s:
                try:
                    if date.fromisoformat(mat_s) <= date.fromisoformat(start_s):
                        fvals["maturity_date"].add(
                            "error", "Maturity date must be after start date."
                        )
                except ValueError:
                    pass

        per_record.append(fvals)

    # Cross-row bank statement running-balance check.
    acct_indices = [i for i, r in enumerate(records) if r.record_type == "bank_account"]
    txn_indices = [i for i, r in enumerate(records) if r.record_type == "bank_txn"]
    if acct_indices and txn_indices:
        acct_map = {f.name: f.normalized_value for f in records[acct_indices[0]].fields}
        opening_s = acct_map.get("opening_balance_paise")
        closing_s = acct_map.get("closing_balance_paise")
        if opening_s is not None:
            running = int(opening_s)
            for idx in txn_indices:
                tmap = {f.name: f.normalized_value for f in records[idx].fields}
                debit = int(tmap.get("debit_paise") or "0")
                credit = int(tmap.get("credit_paise") or "0")
                running = running - debit + credit
                bal_s = tmap.get("balance_paise")
                if bal_s is None or int(bal_s) != running:
                    per_record[idx]["balance_paise"].add(
                        "error",
                        f"Running balance mismatch: expected {running} paise, got {bal_s}.",
                    )
            if closing_s is not None and running != int(closing_s):
                per_record[acct_indices[0]]["closing_balance_paise"].add(
                    "error",
                    f"Statement closing balance mismatch: expected {running}, got {closing_s}.",
                )

    # Cross-row MF holdings total check.
    mf_indices = [i for i, r in enumerate(records) if r.record_type == "mf_holding"]
    mf_total_indices = [i for i, r in enumerate(records) if r.record_type == "mf_total"]
    if mf_indices and mf_total_indices:
        total_map = {f.name: f.normalized_value for f in records[mf_total_indices[0]].fields}
        printed_s = total_map.get("printed_total_paise")
        if printed_s is not None:
            row_sum = 0
            for idx in mf_indices:
                hmap = {f.name: f.normalized_value for f in records[idx].fields}
                if hmap.get("market_value_paise"):
                    row_sum += int(hmap["market_value_paise"])
            if row_sum != int(printed_s):
                per_record[mf_total_indices[0]]["printed_total_paise"].add(
                    "error",
                    f"MF rows sum to {row_sum} paise, printed total is {printed_s}.",
                )

    return per_record, doc_messages
