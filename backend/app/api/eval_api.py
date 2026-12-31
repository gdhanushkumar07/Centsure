"""Read-only Evaluation Lab API serving real stored runs from SQLite."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ApiError, get_app_settings, get_db, require_scope
from app.auth.scope import Scope
from app.config import Settings
from app.models import EvalCase, EvalResult, EvalRun

router = APIRouter(tags=["eval"])


@router.get("/eval/runs")
def list_eval_runs(
    _scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    runs = db.scalars(select(EvalRun).order_by(EvalRun.started_at.desc())).all()
    return {
        "runs": [
            {
                "id": r.id,
                "system": r.system,
                "split": r.split,
                "git_commit": r.git_commit,
                "model": r.model,
                "rules_version": r.rules_version,
                "started_at": r.started_at,
                "finished_at": r.finished_at,
                "metrics": json.loads(r.metrics_json) if r.metrics_json else {},
            }
            for r in runs
        ]
    }


@router.get("/eval/runs/{run_id}")
def get_eval_run(
    run_id: str,
    outcome: str | None = Query(default=None),
    _scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    run = db.get(EvalRun, run_id)
    if run is None:
        raise ApiError(404, "NOT_FOUND", "Evaluation run not found.")
    stmt = select(EvalResult).where(EvalResult.run_id == run.id)
    if outcome:
        stmt = stmt.where(EvalResult.outcome == outcome)
    results = db.scalars(stmt).all()
    return {
        "run": {
            "id": run.id,
            "system": run.system,
            "split": run.split,
            "git_commit": run.git_commit,
            "model": run.model,
            "rules_version": run.rules_version,
            "started_at": run.started_at,
            "finished_at": run.finished_at,
            "metrics": json.loads(run.metrics_json) if run.metrics_json else {},
        },
        "results": [
            {
                "id": res.id,
                "case_id": res.case_id,
                "outcome": res.outcome,
                "checks": json.loads(res.checks_json),
                "latency_ms": res.latency_ms,
            }
            for res in results
        ],
    }


@router.get("/eval/results/{result_id}")
def get_eval_result(
    result_id: str,
    _scope: Scope = Depends(require_scope),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    res = db.get(EvalResult, result_id)
    if res is None:
        raise ApiError(404, "NOT_FOUND", "Evaluation result not found.")
    case = db.get(EvalCase, res.case_id)
    return {
        "id": res.id,
        "run_id": res.run_id,
        "case_id": res.case_id,
        "outcome": res.outcome,
        "checks": json.loads(res.checks_json),
        "answer": json.loads(res.answer_json) if res.answer_json else None,
        "case": json.loads(case.spec_json) if case else None,
        "latency_ms": res.latency_ms,
    }


@router.post("/eval/runs")
def start_eval_run_disabled(
    _scope: Scope = Depends(require_scope),  # noqa: B008
    settings: Settings = Depends(get_app_settings),  # noqa: B008
) -> dict[str, Any]:
    if settings.public_demo:
        raise ApiError(404, "NOT_FOUND", "Evaluation execution is disabled in public demo mode.")
    raise ApiError(
        400,
        "VALIDATION_ERROR",
        "Run evaluations via CLI: python -m eval.run --system centsure --split dev",
    )
