"""Structured intent-driven queries built solely on scoped repository functions."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.auth.scope import Scope
from app.engine.holdings import FixedDeposit, Holding
from app.engine.tax import TaxProfile
from app.retrieval import repository as repo


def to_engine_holding(sh: repo.ScopedHolding) -> Holding:
    return Holding(
        holding_id=sh.holding_id,
        kind=sh.kind,  # type: ignore[arg-type]
        amount_paise=sh.amount_paise,
        as_of_date=sh.as_of_date,
        source_id=sh.source_field_id or sh.holding_id,
        member_id=sh.member_id,
        institution=sh.institution,
    )


def to_engine_fd(sfd: repo.ScopedFD) -> FixedDeposit:
    return FixedDeposit(
        fd_id=sfd.account_id,
        principal_paise=sfd.principal_paise,
        rate_bps=sfd.rate_bps,
        payout=sfd.payout,  # type: ignore[arg-type]
        start_date=sfd.start_date,
        maturity_date=sfd.maturity_date,
        premature_penalty_bps=sfd.premature_penalty_bps,
        held_period_rate_bps=sfd.held_period_rate_bps,
        institution=sfd.institution,
        member_id=sfd.member_id,
        source_id=sfd.source_field_id or sfd.account_id,
    )


def compute_age_years(dob_iso: str | None, as_of: date = date(2027, 3, 31)) -> int | None:
    if not dob_iso:
        return None
    try:
        dob = date.fromisoformat(dob_iso)
    except ValueError:
        return None
    return as_of.year - dob.year - ((as_of.month, as_of.day) < (dob.month, dob.day))


def load_member_tax_profile(
    db: Session,
    scope: Scope,
    member_id: str,
    tax_year: str = "2026-27",
) -> TaxProfile | None:
    mem = repo.get_member(db, scope, member_id)
    if mem is None:
        return None
    row = repo.get_tax_profile_row(db, scope, member_id, tax_year=tax_year)
    age = compute_age_years(mem.date_of_birth)
    is_res = None if mem.is_resident is None else bool(mem.is_resident)

    # Sum existing FD interest for this member from verified promoted FDs.
    member_fds = repo.list_fixed_deposits(db, scope, member_id=member_id)
    existing_fd_int = sum((fd.principal_paise * fd.rate_bps) // 10_000 for fd in member_fds)

    if row is None:
        return None

    other_int = (row.other_interest_paise or 0) + existing_fd_int
    return TaxProfile(
        member_id=member_id,
        tax_year=tax_year,
        regime=row.regime,  # type: ignore[arg-type]
        age_years=age,
        is_resident=is_res,
        salary_gross_paise=row.salary_gross_paise,
        pension_gross_paise=row.pension_gross_paise,
        other_interest_paise=other_int,
        deductions_paise=row.deductions_paise,
        has_special_rate_income=bool(row.has_special_rate_income),
        source=row.source,
        source_id=row.document_id or f"tax_profile:{member_id}:{tax_year}",
    )


def find_member_by_hint(db: Session, scope: Scope, hint: str | None) -> Any | None:
    if not hint:
        return None
    norm = hint.strip().lower()
    members = repo.list_members(db, scope)
    for m in members:
        if m.id.lower() == norm or m.display_name.lower() == norm:
            return m
        if m.display_name.split()[0].lower() == norm or m.relation.lower() == norm:
            return m
    return None


def find_target_fd(
    db: Session,
    scope: Scope,
    *,
    member_hint: str | None = None,
    amount_paise_hint: int | None = None,
    institution_hint: str | None = None,
    caller_member_id: str | None = None,
) -> repo.ScopedFD | None:
    fds = repo.list_fixed_deposits(db, scope)
    if not fds:
        return None
    candidates = fds
    if amount_paise_hint is not None:
        exact = [fd for fd in candidates if fd.principal_paise == amount_paise_hint]
        if exact:
            return exact[0]
    if member_hint:
        mem = find_member_by_hint(db, scope, member_hint)
        if mem is not None:
            narrowed = [fd for fd in candidates if fd.member_id == mem.id]
            if narrowed:
                candidates = narrowed
    if institution_hint:
        ih = institution_hint.lower()
        narrowed = [fd for fd in candidates if ih in fd.institution.lower()]
        if narrowed:
            candidates = narrowed
    if len(candidates) == 1:
        return candidates[0]
    if caller_member_id is not None:
        own = [fd for fd in candidates if fd.member_id == caller_member_id]
        if len(own) == 1:
            return own[0]
    return candidates[0]
