"""Health, model reliability monitoring, and tamper-evident audit history endpoints."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import enforce_rate_limit, get_current_user, get_optional_user
from app.core.config import get_settings
from app.db.models import AuditLog, ForecastRun, User
from app.db.session import check_db_health, get_db
from app.schemas.api import (
    AuditEntryOut,
    AuditHistoryResponse,
    HealthResponse,
    ModelReliabilityResponse,
    OutcomeEvaluationRequest,
)
from app.services.audit import verify_audit_chain
from app.services.reliability import get_latest_reliability, record_forecast_outcome

router = APIRouter(tags=["Operations & Audit"], dependencies=[Depends(enforce_rate_limit)])


@router.get("/health", response_model=HealthResponse)
def health(db: Session = Depends(get_db)) -> HealthResponse:
    settings = get_settings()
    db_ok = check_db_health(db)
    rel = get_latest_reliability(db) if db_ok else None
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        service=settings.app_name,
        version="0.1.0",
        database_ok=db_ok,
        model_version=settings.model_version,
        formula_version=settings.formula_version,
        signals_suspended=bool(rel and rel.signals_suspended),
        timestamp_utc=datetime.now(UTC),
    )


@router.get("/reliability", response_model=ModelReliabilityResponse)
def get_reliability(db: Session = Depends(get_db)) -> ModelReliabilityResponse:
    rel = get_latest_reliability(db)
    return ModelReliabilityResponse(
        model_version=rel.model_version,
        formula_version=rel.formula_version,
        evaluated_forecasts=rel.evaluated_forecasts,
        directional_accuracy=rel.directional_accuracy,
        mean_absolute_error=rel.mean_absolute_error,
        interval_coverage_rate=rel.interval_coverage_rate,
        benchmark_excess_return=rel.benchmark_excess_return,
        drift_score=rel.drift_score,
        is_calibrated=rel.is_calibrated,
        signals_suspended=rel.signals_suspended,
        suspension_reason=rel.suspension_reason,
        evaluated_at=rel.evaluated_at,
    )


@router.post(
    "/reliability/evaluate",
    response_model=ModelReliabilityResponse,
    status_code=status.HTTP_201_CREATED,
)
def evaluate_outcome(
    body: OutcomeEvaluationRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ModelReliabilityResponse:
    fct = db.get(ForecastRun, body.forecast_id)
    if not fct:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Forecast run not found.")
    gen_ts = (
        fct.generated_at.replace(tzinfo=UTC)
        if fct.generated_at.tzinfo is None
        else fct.generated_at
    )
    real_ts = (
        body.realized_at.replace(tzinfo=UTC)
        if body.realized_at.tzinfo is None
        else body.realized_at
    )
    if real_ts <= gen_ts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Realized outcome timestamp must be strictly after forecast generation (anti-lookahead check).",
        )
    rel = record_forecast_outcome(
        db,
        forecast=fct,
        realized_price=body.realized_price,
        benchmark_return=body.benchmark_return,
        realized_at=real_ts,
        actor_user_id=user.user_id,
    )
    return ModelReliabilityResponse(
        model_version=rel.model_version,
        formula_version=rel.formula_version,
        evaluated_forecasts=rel.evaluated_forecasts,
        directional_accuracy=rel.directional_accuracy,
        mean_absolute_error=rel.mean_absolute_error,
        interval_coverage_rate=rel.interval_coverage_rate,
        benchmark_excess_return=rel.benchmark_excess_return,
        drift_score=rel.drift_score,
        is_calibrated=rel.is_calibrated,
        signals_suspended=rel.signals_suspended,
        suspension_reason=rel.suspension_reason,
        evaluated_at=rel.evaluated_at,
    )


@router.get("/audit", response_model=AuditHistoryResponse)
def get_audit_history(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
) -> AuditHistoryResponse:
    chain_valid, total = verify_audit_chain(db)
    rows = list(
        db.scalars(select(AuditLog).order_by(AuditLog.sequence_no.desc()).limit(limit)).all()
    )
    visible = [
        r for r in rows if r.actor_user_id is None or (user and r.actor_user_id == user.user_id)
    ]
    return AuditHistoryResponse(
        chain_valid=chain_valid,
        total_entries=total,
        entries=[
            AuditEntryOut(
                audit_id=r.audit_id,
                sequence_no=r.sequence_no,
                actor_user_id=r.actor_user_id,
                action=r.action,
                resource_type=r.resource_type,
                resource_id=r.resource_id,
                run_scope=r.run_scope,
                payload_summary=r.payload_summary or {},
                prev_hash=r.prev_hash,
                entry_hash=r.entry_hash,
                created_at=r.created_at,
            )
            for r in visible
        ],
    )
