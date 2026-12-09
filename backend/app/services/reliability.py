"""Model quality monitoring, out-of-sample outcome tracking, and signal suspension."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import ForecastOutcome, ForecastRun, ModelReliabilitySnapshot
from app.services.audit import record_audit_event


def record_forecast_outcome(
    db: Session,
    *,
    forecast: ForecastRun,
    realized_price: float,
    benchmark_return: float,
    realized_at: datetime,
    actor_user_id: str | None = None,
) -> ModelReliabilitySnapshot:
    """Record realized outcome for an existing forecast (preventing look-ahead bias) and evaluate drift."""
    realized_return = round((realized_price - forecast.starting_price) / forecast.starting_price, 5)
    within_interval = forecast.lower_estimate <= realized_return <= forecast.upper_estimate
    direction_correct = (realized_return >= 0 and forecast.expected_return >= 0) or (
        realized_return < 0 and forecast.expected_return < 0
    )
    abs_error = round(abs(realized_return - forecast.expected_return), 5)

    existing = db.scalar(
        select(ForecastOutcome).where(ForecastOutcome.forecast_id == forecast.forecast_id)
    )
    if existing:
        existing.realized_price = realized_price
        existing.realized_return = realized_return
        existing.benchmark_return = benchmark_return
        existing.within_interval = within_interval
        existing.direction_correct = direction_correct
        existing.abs_error = abs_error
        existing.realized_at = realized_at
    else:
        db.add(
            ForecastOutcome(
                forecast_id=forecast.forecast_id,
                realized_price=realized_price,
                realized_return=realized_return,
                benchmark_return=benchmark_return,
                within_interval=within_interval,
                direction_correct=direction_correct,
                abs_error=abs_error,
                realized_at=realized_at,
            )
        )
    db.flush()

    snapshot = evaluate_model_reliability(db, actor_user_id=actor_user_id)
    return snapshot


def evaluate_model_reliability(
    db: Session, *, actor_user_id: str | None = None
) -> ModelReliabilitySnapshot:
    """Compute walk-forward reliability metrics and suspend signals if model drifts."""
    settings = get_settings()
    outcomes = list(
        db.scalars(select(ForecastOutcome).order_by(ForecastOutcome.realized_at.asc())).all()
    )
    n = len(outcomes)

    if n == 0:
        snap = ModelReliabilitySnapshot(
            model_version=settings.model_version,
            formula_version=settings.formula_version,
            evaluated_forecasts=0,
            directional_accuracy=None,
            mean_absolute_error=None,
            interval_coverage_rate=None,
            benchmark_excess_return=None,
            drift_score=0.0,
            is_calibrated=False,
            signals_suspended=False,
            suspension_reason=None,
            evaluated_at=datetime.now(UTC),
        )
        db.add(snap)
        db.flush()
        return snap

    dir_acc = round(sum(1 for o in outcomes if o.direction_correct) / n, 4)
    mae = round(sum(o.abs_error for o in outcomes) / n, 5)
    coverage = round(sum(1 for o in outcomes if o.within_interval) / n, 4)
    excess = round(sum((o.realized_return - o.benchmark_return) for o in outcomes) / n, 5)

    # Drift compares recent window MAE vs overall MAE (or baseline threshold)
    recent = outcomes[-min(5, n) :]
    recent_mae = sum(o.abs_error for o in recent) / len(recent)
    drift_score = round(abs(recent_mae - 0.04) + max(0.0, 0.50 - dir_acc) * 0.2, 4)

    is_calibrated = n >= 5 and coverage >= 0.65
    signals_suspended = False
    suspension_reason = None
    if n >= 3 and (dir_acc < 0.40 or recent_mae > 0.18):
        signals_suspended = True
        suspension_reason = (
            f"Model reliability degraded (directional_accuracy={dir_acc:.1%}, recent_mae={recent_mae:.2%}); "
            "active signals suspended pending recalibration."
        )

    snap = ModelReliabilitySnapshot(
        model_version=settings.model_version,
        formula_version=settings.formula_version,
        evaluated_forecasts=n,
        directional_accuracy=dir_acc,
        mean_absolute_error=mae,
        interval_coverage_rate=coverage,
        benchmark_excess_return=excess,
        drift_score=drift_score,
        is_calibrated=is_calibrated,
        signals_suspended=signals_suspended,
        suspension_reason=suspension_reason,
        evaluated_at=datetime.now(UTC),
    )
    db.add(snap)
    db.flush()

    record_audit_event(
        db,
        action="MODEL_RELIABILITY_EVALUATED",
        resource_type="model_reliability",
        resource_id=snap.reliability_id,
        actor_user_id=actor_user_id,
        payload_summary={
            "evaluated_forecasts": n,
            "directional_accuracy": dir_acc,
            "is_calibrated": is_calibrated,
            "signals_suspended": signals_suspended,
        },
    )
    return snap


def get_latest_reliability(db: Session) -> ModelReliabilitySnapshot:
    """Return latest reliability snapshot, creating an initial uncalibrated record if none exists."""
    latest = db.scalar(
        select(ModelReliabilitySnapshot)
        .order_by(ModelReliabilitySnapshot.evaluated_at.desc())
        .limit(1)
    )
    if latest:
        return latest
    return evaluate_model_reliability(db)
