import json
import logging
import time
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import Settings, get_settings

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
    rules_file = settings.rules_file
    if not rules_file.exists():
        return {"status": "missing", "verified": False, "path": str(rules_file)}
    return {"status": "present_unverified", "verified": False, "path": str(rules_file)}


def _check_llm_state(settings: Settings) -> dict[str, Any]:
    configured = bool(settings.groq_api_key.strip())
    return {
        "enabled": settings.llm_enabled,
        "provider": "groq",
        "model": settings.llm_model,
        "api_key_configured": configured,
        "streaming": False,
    }


def _check_db_state(settings: Settings) -> dict[str, Any]:
    # Database schema and migrations are added in Phase 3.
    return {
        "status": "not_initialized",
        "engine": "sqlite",
        "configured": bool(settings.database_url),
    }


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    logger = _configure_logging(cfg.log_level)

    app = FastAPI(
        title="Centsure API",
        version="0.1.0",
        description="Proof of concept for a financial AI that never makes up numbers.",
    )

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
        return {
            "status": "ok",
            "db": _check_db_state(cfg),
            "rules": _check_rules_state(cfg),
            "llm": _check_llm_state(cfg),
            "public_demo": cfg.public_demo,
        }

    return app


app = create_app()
