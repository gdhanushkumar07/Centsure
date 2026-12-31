import json
import logging
import time
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import chat as chat_api
from app.api import demo as demo_api
from app.api import documents as documents_api
from app.api import eval_api
from app.api import reviews as reviews_api
from app.api.deps import ApiError
from app.api.ratelimit import SlidingWindowRateLimiter
from app.auth.scope import seed_demo_families
from app.config import Settings, get_settings
from app.db import (
    Base,
    check_db_connectivity,
    create_db_engine,
    ensure_fts_table,
    make_session_factory,
)
from app.engine.rules import inspect_rules_file

API_PREFIX = "/api/v1"


def _configure_logging(level: str) -> logging.Logger:
    logger = logging.getLogger("centsure")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    return logger


def _check_rules_state(settings: Settings) -> dict[str, Any]:
    return inspect_rules_file(settings.rules_file)


def _check_llm_state(settings: Settings) -> dict[str, Any]:
    configured = bool(settings.groq_api_key.strip())
    return {
        "enabled": settings.llm_enabled,
        "provider": "groq",
        "model": settings.llm_model,
        "api_key_configured": configured,
        "streaming": False,
    }


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    logger = _configure_logging(cfg.log_level)

    engine = create_db_engine(cfg.database_url)
    Base.metadata.create_all(bind=engine)
    ensure_fts_table(engine)
    session_factory = make_session_factory(engine)
    if cfg.families_file.exists():
        with session_factory() as db:
            seed_demo_families(db, cfg.families_file)

    app = FastAPI(
        title="Centsure API",
        version="0.1.0",
        description="Proof of concept for a financial AI that never makes up numbers.",
    )
    app.state.settings = cfg
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.chat_limiter = SlidingWindowRateLimiter(max_requests=10, window_seconds=60)
    app.state.upload_limiter = SlidingWindowRateLimiter(max_requests=10, window_seconds=3600)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_logging_middleware(request: Request, call_next):
        trace_id = request.headers.get("X-Trace-Id") or str(uuid.uuid4())
        request.state.trace_id = trace_id
        start = time.perf_counter()
        response = await call_next(request)
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        response.headers["X-Trace-Id"] = trace_id
        logger.info(
            json.dumps(
                {
                    "trace_id": trace_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "latency_ms": latency_ms,
                }
            )
        )
        return response

    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError):
        trace_id = getattr(request.state, "trace_id", str(uuid.uuid4()))
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "trace_id": trace_id,
                }
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        trace_id = getattr(request.state, "trace_id", str(uuid.uuid4()))
        logger.error(
            json.dumps(
                {
                    "trace_id": trace_id,
                    "error": exc.__class__.__name__,
                    "path": request.url.path,
                }
            )
        )
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "INTERNAL",
                    "message": "An unexpected internal error occurred.",
                    "trace_id": trace_id,
                }
            },
        )

    @app.get(f"{API_PREFIX}/health", tags=["system"])
    def health() -> dict[str, Any]:
        with session_factory() as db:
            db_state = check_db_connectivity(db)
        return {
            "status": "ok" if db_state.get("status") == "ok" else "degraded",
            "db": db_state,
            "rules": _check_rules_state(cfg),
            "llm": _check_llm_state(cfg),
            "public_demo": cfg.public_demo,
        }

    app.include_router(demo_api.router, prefix=API_PREFIX)
    app.include_router(documents_api.router, prefix=API_PREFIX)
    app.include_router(reviews_api.router, prefix=API_PREFIX)
    app.include_router(chat_api.router, prefix=API_PREFIX)
    app.include_router(eval_api.router, prefix=API_PREFIX)

    return app


app = create_app()
