"""Tenant/member scope enforcement and HMAC-signed demo persona tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Family, Member, TaxProfileRow, User, utc_now

TOKEN_TTL_SECONDS = 24 * 60 * 60


@dataclass(frozen=True)
class Scope:
    family_id: str
    user_id: str
    role: Literal["head", "member"]
    member_ids: frozenset[str]

    def can_access_member(self, member_id: str | None) -> bool:
        if self.role == "head":
            return True
        return member_id is not None and member_id in self.member_ids


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64url_decode(encoded: str) -> bytes:
    pad = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + pad)


def issue_demo_token(user: User, secret: str, ttl_seconds: int = TOKEN_TTL_SECONDS) -> dict:
    exp = int(time.time()) + ttl_seconds
    payload = {"sub": user.id, "fam": user.family_id, "role": user.role, "exp": exp}
    body = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    token = f"{body}.{_b64url_encode(sig)}"
    return {"token": token, "expires_at": exp, "persona_id": user.id}


def resolve_scope_from_token(token: str, secret: str, db: Session) -> Scope | None:
    parts = token.split(".")
    if len(parts) != 2:
        return None
    body, sig_b64 = parts
    expected_sig = hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    try:
        provided_sig = _b64url_decode(sig_b64)
    except Exception:
        return None
    if not hmac.compare_digest(expected_sig, provided_sig):
        return None
    try:
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
    except Exception:
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None

    user = db.get(User, payload.get("sub"))
    if user is None or user.family_id != payload.get("fam"):
        return None

    if user.role == "head":
        ids = db.scalars(select(Member.id).where(Member.family_id == user.family_id)).all()
        return Scope(
            family_id=user.family_id,
            user_id=user.id,
            role="head",
            member_ids=frozenset(ids),
        )
    own = frozenset([user.member_id]) if user.member_id else frozenset()
    return Scope(family_id=user.family_id, user_id=user.id, role="member", member_ids=own)


def seed_demo_families(db: Session, families_yaml: Path) -> dict[str, int]:
    """Idempotently seed synthetic families, members, demo personas, and stated tax profiles."""
    if not families_yaml.exists():
        raise FileNotFoundError(f"families.yaml not found at {families_yaml}")
    data = yaml.safe_load(families_yaml.read_text(encoding="utf-8"))
    counts = {"families": 0, "members": 0, "users": 0, "tax_profiles": 0}

    for fam in data["families"]:
        if db.get(Family, fam["id"]) is None:
            db.add(Family(id=fam["id"], name=fam["name"], created_at=utc_now()))
            counts["families"] += 1
        db.flush()

        for mem in fam["members"]:
            if db.get(Member, mem["id"]) is None:
                db.add(
                    Member(
                        id=mem["id"],
                        family_id=fam["id"],
                        display_name=mem["display_name"],
                        relation=mem["relation"],
                        date_of_birth=mem.get("date_of_birth"),
                        is_resident=(
                            None
                            if mem.get("is_resident") is None
                            else (1 if mem["is_resident"] else 0)
                        ),
                        created_at=utc_now(),
                    )
                )
                counts["members"] += 1
            db.flush()

            persona_id = mem.get("persona_id")
            if persona_id and db.get(User, persona_id) is None:
                db.add(
                    User(
                        id=persona_id,
                        family_id=fam["id"],
                        member_id=mem["id"],
                        display_name=mem["display_name"],
                        role=mem["role"],
                        created_at=utc_now(),
                    )
                )
                counts["users"] += 1

            tp = mem.get("tax_profile")
            if tp:
                existing = db.scalar(
                    select(TaxProfileRow).where(
                        TaxProfileRow.member_id == mem["id"],
                        TaxProfileRow.tax_year == tp["tax_year"],
                    )
                )
                if existing is None:
                    db.add(
                        TaxProfileRow(
                            family_id=fam["id"],
                            member_id=mem["id"],
                            tax_year=tp["tax_year"],
                            regime=tp.get("regime"),
                            salary_gross_paise=tp.get("salary_gross_paise"),
                            pension_gross_paise=tp.get("pension_gross_paise"),
                            other_interest_paise=tp.get("other_interest_paise"),
                            deductions_paise=tp.get("deductions_paise"),
                            has_special_rate_income=0,
                            source=tp.get("source", "user_stated"),
                            updated_at=utc_now(),
                        )
                    )
                    counts["tax_profiles"] += 1

    db.commit()
    return counts
