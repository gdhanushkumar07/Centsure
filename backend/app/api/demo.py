"""Demo persona auth, member listing, reset, and per-tax-year tax profile endpoints."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import ApiError, get_app_settings, get_db, require_scope
from app.auth.scope import Scope, issue_demo_token, seed_demo_families
from app.config import Settings
from app.models import (
    Account,
    Conflict,
    Document,
    ExtractedRecord,
    Member,
    TaxProfileRow,
    User,
    utc_now,
)

router = APIRouter(tags=["demo"])


class LoginRequest(BaseModel):
    persona_id: str


class TaxProfileUpdate(BaseModel):
    tax_year: str = "2026-27"
    regime: str | None = None
    salary_gross_paise: int | None = None
    pension_gross_paise: int | None = None
    other_interest_paise: int | None = None
    deductions_paise: int | None = None
    has_special_rate_income: bool = False


@router.get("/demo/personas")
def list_personas(db: Session = Depends(get_db)) -> dict[str, Any]:  # noqa: B008
    users = db.scalars(select(User).order_by(User.family_id, User.role.desc(), User.id)).all()
    return {
        "personas": [
            {
                "persona_id": u.id,
                "display_name": u.display_name,
                "family_id": u.family_id,
                "member_id": u.member_id,
                "role": u.role,
            }
            for u in users
        ]
    }


@router.post("/demo/login")
def demo_login(
    body: LoginRequest,
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_app_settings),  # noqa: B008
) -> dict[str, Any]:
    user = db.get(User, body.persona_id)
    if user is None:
        raise ApiError(404, "NOT_FOUND", "Persona not found.")
    issued = issue_demo_token(user, settings.app_secret)
    return {
        **issued,
        "role": user.role,
        "display_name": user.display_name,
        "member_id": user.member_id,
    }


@router.post("/demo/reset")
def demo_reset(
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_app_settings),  # noqa: B008
) -> dict[str, Any]:
    if scope.role != "head":
        raise ApiError(404, "NOT_FOUND", "Only the family head can reset demo data.")

    # Remove stored files belonging to this family.
    docs = db.scalars(select(Document).where(Document.family_id == scope.family_id)).all()
    for doc in docs:
        p = Path(doc.stored_path)
        if p.exists() and p.is_file():
            try:
                p.unlink()
            except OSError:
                pass

    db.execute(delete(Conflict).where(Conflict.family_id == scope.family_id))
    db.execute(delete(Account).where(Account.family_id == scope.family_id))
    db.execute(delete(ExtractedRecord).where(ExtractedRecord.family_id == scope.family_id))
    db.execute(delete(Document).where(Document.family_id == scope.family_id))
    db.execute(delete(TaxProfileRow).where(TaxProfileRow.family_id == scope.family_id))
    db.commit()

    counts = seed_demo_families(db, settings.families_file)
    return {"reset": True, "seeded": counts}


@router.get("/members")
def list_members(
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    members = db.scalars(
        select(Member).where(
            Member.family_id == scope.family_id,
            Member.id.in_(scope.member_ids),
        )
    ).all()
    return {
        "members": [
            {
                "id": m.id,
                "display_name": m.display_name,
                "relation": m.relation,
                "date_of_birth": m.date_of_birth,
                "is_resident": None if m.is_resident is None else bool(m.is_resident),
            }
            for m in members
        ]
    }


@router.get("/members/{member_id}/tax-profile")
def get_tax_profile(
    member_id: str,
    tax_year: str = Query(default="2026-27"),
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    if not scope.can_access_member(member_id):
        raise ApiError(404, "NOT_FOUND", "Member not found.")
    member = db.get(Member, member_id)
    if member is None or member.family_id != scope.family_id:
        raise ApiError(404, "NOT_FOUND", "Member not found.")

    tp = db.scalar(
        select(TaxProfileRow).where(
            TaxProfileRow.family_id == scope.family_id,
            TaxProfileRow.member_id == member_id,
            TaxProfileRow.tax_year == tax_year,
        )
    )
    if tp is None:
        return {"member_id": member_id, "tax_year": tax_year, "profile": None}
    return {
        "member_id": member_id,
        "tax_year": tax_year,
        "profile": {
            "regime": tp.regime,
            "salary_gross_paise": tp.salary_gross_paise,
            "pension_gross_paise": tp.pension_gross_paise,
            "other_interest_paise": tp.other_interest_paise,
            "deductions_paise": tp.deductions_paise,
            "has_special_rate_income": bool(tp.has_special_rate_income),
            "source": tp.source,
            "document_id": tp.document_id,
            "updated_at": tp.updated_at,
        },
    }


@router.put("/members/{member_id}/tax-profile")
def upsert_tax_profile(
    member_id: str,
    body: TaxProfileUpdate,
    scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    if not scope.can_access_member(member_id):
        raise ApiError(404, "NOT_FOUND", "Member not found.")
    member = db.get(Member, member_id)
    if member is None or member.family_id != scope.family_id:
        raise ApiError(404, "NOT_FOUND", "Member not found.")
    if body.regime is not None and body.regime not in ("new", "old"):
        raise ApiError(422, "INVALID_FIELD_VALUE", "regime must be 'new' or 'old'.")

    tp = db.scalar(
        select(TaxProfileRow).where(
            TaxProfileRow.family_id == scope.family_id,
            TaxProfileRow.member_id == member_id,
            TaxProfileRow.tax_year == body.tax_year,
        )
    )
    if tp is None:
        tp = TaxProfileRow(
            family_id=scope.family_id,
            member_id=member_id,
            tax_year=body.tax_year,
            source="user_stated",
            updated_at=utc_now(),
        )
        db.add(tp)

    tp.regime = body.regime
    tp.salary_gross_paise = body.salary_gross_paise
    tp.pension_gross_paise = body.pension_gross_paise
    tp.other_interest_paise = body.other_interest_paise
    tp.deductions_paise = body.deductions_paise
    tp.has_special_rate_income = 1 if body.has_special_rate_income else 0
    tp.source = "user_stated"
    tp.document_id = None
    tp.updated_at = utc_now()
    db.commit()
    return {
        "member_id": member_id,
        "tax_year": body.tax_year,
        "regime": tp.regime,
        "source": tp.source,
        "updated_at": tp.updated_at,
    }
