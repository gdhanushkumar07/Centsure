"""Shared FastAPI dependencies and structured error helpers."""

from __future__ import annotations

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from app.auth.scope import Scope, resolve_scope_from_token
from app.config import Settings


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request):
    factory = request.app.state.session_factory
    db: Session = factory()
    try:
        yield db
    finally:
        db.close()


def require_scope(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_app_settings),  # noqa: B008
) -> Scope:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ApiError(401, "UNAUTHENTICATED", "Missing or invalid Bearer token.")
    token = authorization.split(" ", 1)[1].strip()
    scope = resolve_scope_from_token(token, settings.app_secret, db)
    if scope is None:
        raise ApiError(401, "UNAUTHENTICATED", "Invalid or expired demo token.")
    return scope
