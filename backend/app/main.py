"""FastAPI application entrypoint for SignalDesk AI."""

import logging
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import inspect, text

from app.api.routes import (
    audit_reliability,
    auth,
    claims,
    market,
    portfolios,
    scans,
    scenarios,
    signals_forecasts,
)
from app.core.config import get_settings
from app.core.security import RedactingFilter
from app.db.session import create_app_engine, engine, session_scope
from app.schemas.api import ErrorDetail, ErrorResponse
from app.services.market_data import seed_instruments_if_empty

logging.basicConfig(level=logging.INFO)
for _handler in logging.getLogger().handlers:
    _handler.addFilter(RedactingFilter())

logger = logging.getLogger(__name__)


def _ensure_schema_migrated() -> None:
    """Apply Alembic migrations on startup without bypassing migration history via create_all."""
    settings = get_settings()
    if settings.env == "test":
        return

    created_temp_engine = str(engine.url) != settings.database_url
    target_engine = create_app_engine(settings.database_url) if created_temp_engine else engine
    try:
        insp = inspect(target_engine)
        existing_tables = set(insp.get_table_names())
        app_tables = existing_tables - {"alembic_version"}

        has_alembic_rev = False
        if "alembic_version" in existing_tables:
            with target_engine.connect() as conn:
                has_alembic_rev = (
                    conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).first()
                    is not None
                )

        if app_tables and not has_alembic_rev:
            logger.warning(
                "Database already has application tables (%d) without an Alembic revision recorded. "
                "Skipping automatic migration to avoid table-exists conflicts; verify schema parity "
                "and reconcile alembic_version before running alembic upgrade head.",
                len(app_tables),
            )
            return
    finally:
        if created_temp_engine:
            target_engine.dispose()

    project_root = Path(__file__).resolve().parents[2]
    alembic_ini = project_root / "alembic.ini"
    if alembic_ini.exists():
        cfg = AlembicConfig(str(alembic_ini))
        cfg.set_main_option("script_location", str(project_root / "backend" / "migrations"))
        cfg.set_main_option("sqlalchemy.url", settings.database_url)
        alembic_command.upgrade(cfg, "head")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    if settings.env != "test":
        _ensure_schema_migrated()
        with session_scope() as db:
            seed_instruments_if_empty(db)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description=(
            "SignalDesk AI backend API for Indian equity research, claim verification, "
            "multi-agent debate, deterministic forecasting, stock scanning, signals, and paper trading."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
    )

    @app.middleware("http")
    async def security_and_size_guard(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        request.state.request_id = request_id

        content_length = request.headers.get("content-length")
        if content_length and int(content_length) > settings.max_request_bytes:
            err = ErrorResponse(
                error=ErrorDetail(
                    code="PAYLOAD_TOO_LARGE",
                    message=f"Request body exceeds {settings.max_request_bytes} bytes limit.",
                ),
                request_id=request_id,
                timestamp_utc=datetime.now(UTC),
            )
            return JSONResponse(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE, content=err.model_dump(mode="json")
            )

        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        err = ErrorResponse(
            error=ErrorDetail(code=f"HTTP_{exc.status_code}", message=str(exc.detail)),
            request_id=getattr(request.state, "request_id", None),
            timestamp_utc=datetime.now(UTC),
        )
        return JSONResponse(status_code=exc.status_code, content=err.model_dump(mode="json"))

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        err = ErrorResponse(
            error=ErrorDetail(
                code="VALIDATION_ERROR",
                message="Request payload failed schema validation.",
                details={"errors": exc.errors()},
            ),
            request_id=getattr(request.state, "request_id", None),
            timestamp_utc=datetime.now(UTC),
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, content=err.model_dump(mode="json")
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.exception("Unhandled backend error on %s", request.url.path)
        err = ErrorResponse(
            error=ErrorDetail(
                code="INTERNAL_SERVER_ERROR",
                message="An unexpected internal error occurred. No internal details are exposed.",
            ),
            request_id=getattr(request.state, "request_id", None),
            timestamp_utc=datetime.now(UTC),
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, content=err.model_dump(mode="json")
        )

    prefix = settings.api_v1_prefix
    app.include_router(auth.router, prefix=prefix)
    app.include_router(market.router, prefix=prefix)
    app.include_router(scans.router, prefix=prefix)
    app.include_router(signals_forecasts.router, prefix=prefix)
    app.include_router(claims.router, prefix=prefix)
    app.include_router(scenarios.router, prefix=prefix)
    app.include_router(portfolios.router, prefix=prefix)
    app.include_router(audit_reliability.router, prefix=prefix)

    return app


app = create_app()
