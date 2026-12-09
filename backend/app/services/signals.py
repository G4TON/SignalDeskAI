"""BUY/SELL Signal Engine with strict state machine transitions and revalidation."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    ForecastRun,
    MarketSnapshot,
    ModelReliabilitySnapshot,
    SignalRecord,
    SignalTransition,
)
from app.schemas.enums import SignalState
from app.services.audit import record_audit_event
from app.services.forecast import HORIZON_DAYS

# Explicit directed state transition graph enforced by backend
ALLOWED_SIGNAL_TRANSITIONS: dict[SignalState, set[SignalState]] = {
    SignalState.NO_SIGNAL: {SignalState.WATCH, SignalState.BUY_CONDITION_MET, SignalState.WAIT},
    SignalState.WATCH: {
        SignalState.BUY_CONDITION_MET,
        SignalState.WAIT,
        SignalState.RECHECK_REQUIRED,
        SignalState.EXPIRED,
        SignalState.NO_SIGNAL,
    },
    SignalState.BUY_CONDITION_MET: {
        SignalState.HOLD,
        SignalState.WAIT,
        SignalState.RECHECK_REQUIRED,
        SignalState.EXPIRED,
        SignalState.EXIT_CONDITION_MET,
    },
    SignalState.HOLD: {
        SignalState.EXIT_CONDITION_MET,
        SignalState.RECHECK_REQUIRED,
        SignalState.EXPIRED,
        SignalState.CLOSED,
    },
    SignalState.EXIT_CONDITION_MET: {
        SignalState.CLOSED,
        SignalState.RECHECK_REQUIRED,
        SignalState.EXPIRED,
    },
    SignalState.WAIT: {
        SignalState.WATCH,
        SignalState.BUY_CONDITION_MET,
        SignalState.RECHECK_REQUIRED,
        SignalState.EXPIRED,
        SignalState.NO_SIGNAL,
    },
    SignalState.RECHECK_REQUIRED: {
        SignalState.WATCH,
        SignalState.BUY_CONDITION_MET,
        SignalState.HOLD,
        SignalState.WAIT,
        SignalState.EXPIRED,
        SignalState.NO_SIGNAL,
    },
    SignalState.EXPIRED: {SignalState.RECHECK_REQUIRED, SignalState.CLOSED},
    SignalState.CLOSED: set(),
}


def _are_signals_suspended(db: Session) -> tuple[bool, str | None]:
    latest = db.scalar(
        select(ModelReliabilitySnapshot)
        .order_by(ModelReliabilitySnapshot.evaluated_at.desc())
        .limit(1)
    )
    if latest and latest.signals_suspended:
        return True, latest.suspension_reason or "Signals suspended due to model reliability check."
    return False, None


def create_or_update_signal_from_forecast(
    db: Session,
    *,
    forecast: ForecastRun,
    snapshot: MarketSnapshot,
    user_id: str | None = None,
    virtual_capital: float = 1_000_000.0,
) -> SignalRecord:
    """Derive a deterministic BUY/SELL/WATCH signal from a validated forecast run.

    Never creates a simulated position automatically when displaying a BUY signal.
    """
    suspended, suspension_reason = _are_signals_suspended(db)
    price = forecast.starting_price
    days = HORIZON_DAYS.get(forecast.forecast_horizon, 30)
    now = datetime.now(UTC)
    expiry = now + timedelta(days=max(2, min(days, 14)))

    gross_ret = forecast.expected_return + float(
        forecast.transaction_cost_assumptions.get("total_round_trip_cost_pct", 0.003)
    )
    net_ret = forecast.expected_return

    entry_min = round(price * 0.985, 2)
    entry_max = round(price * 1.010, 2)
    profit_target = round(price * (1.0 + max(0.02, forecast.upper_estimate * 0.80)), 2)
    risk_threshold = round(price * (1.0 + min(-0.02, forecast.downside_estimate)), 2)

    # Max 10% single-position allocation for first-time retail investor safety
    max_alloc = virtual_capital * 0.10
    est_qty = max(1, int(max_alloc // price))

    if suspended or snapshot.is_halted or snapshot.circuit_limit_hit:
        state = SignalState.WAIT
        recheck_reason = suspension_reason or "Market halt or circuit limit active."
    elif net_ret >= 0.015 and forecast.probability_positive >= 0.56:
        state = SignalState.BUY_CONDITION_MET
        recheck_reason = None
    elif net_ret > 0.0 and forecast.probability_positive >= 0.50:
        state = SignalState.WATCH
        recheck_reason = None
    elif net_ret < -0.02:
        state = SignalState.EXIT_CONDITION_MET
        recheck_reason = None
    else:
        state = SignalState.NO_SIGNAL
        recheck_reason = None

    signal = SignalRecord(
        instrument_id=forecast.instrument_id,
        ticker=forecast.ticker,
        forecast_id=forecast.forecast_id,
        run_scope=forecast.run_scope,
        scenario_id=forecast.scenario_id,
        user_id=user_id,
        state=state.value,
        entry_conditions=(
            f"Enter only within ₹{entry_min:,.2f}–₹{entry_max:,.2f} during open market session "
            f"with no active circuit limit."
        ),
        eligible_entry_min=entry_min,
        eligible_entry_max=entry_max,
        profit_target=profit_target,
        risk_threshold=risk_threshold,
        thesis_invalidation=(
            f"Invalidate thesis if price closes below ₹{risk_threshold:,.2f} or new verified evidence "
            f"contradicts supporting claims."
        ),
        forecast_expiry=expiry,
        estimated_quantity=est_qty,
        estimated_gross_return=round(gross_ret, 5),
        estimated_net_return=round(net_ret, 5),
        recheck_reason=recheck_reason,
        updated_at=now,
    )
    db.add(signal)
    db.flush()

    record_audit_event(
        db,
        action="SIGNAL_CREATED",
        resource_type="signal",
        resource_id=signal.signal_id,
        actor_user_id=user_id,
        run_scope=forecast.run_scope,
        payload_summary={"state": signal.state, "forecast_id": forecast.forecast_id},
    )
    return signal


def revalidate_signal(
    db: Session, signal: SignalRecord, latest_price: float | None = None
) -> SignalRecord:
    """Expire stale signals or flag RECHECK_REQUIRED on material price drift / model suspension."""
    now = datetime.now(UTC)
    expiry = signal.forecast_expiry
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=UTC)

    current_state = SignalState(signal.state)
    if current_state in {SignalState.CLOSED, SignalState.EXPIRED}:
        return signal

    suspended, reason = _are_signals_suspended(db)
    if suspended:
        return transition_signal_state(
            db,
            signal=signal,
            target_state=SignalState.WAIT,
            reason=reason or "Model reliability check suspended active signals.",
            actor_user_id=None,
        )

    if now >= expiry:
        return transition_signal_state(
            db,
            signal=signal,
            target_state=SignalState.EXPIRED,
            reason="Signal forecast horizon validity window expired.",
            actor_user_id=None,
        )

    if latest_price is not None:
        if latest_price <= signal.risk_threshold and current_state in {
            SignalState.HOLD,
            SignalState.BUY_CONDITION_MET,
        }:
            return transition_signal_state(
                db,
                signal=signal,
                target_state=SignalState.EXIT_CONDITION_MET,
                reason=f"Price ₹{latest_price:.2f} breached risk threshold ₹{signal.risk_threshold:.2f}.",
                actor_user_id=None,
            )
        if current_state == SignalState.BUY_CONDITION_MET and (
            latest_price > signal.eligible_entry_max * 1.03
            or latest_price < signal.eligible_entry_min * 0.97
        ):
            return transition_signal_state(
                db,
                signal=signal,
                target_state=SignalState.RECHECK_REQUIRED,
                reason=f"Price ₹{latest_price:.2f} moved outside eligible entry band.",
                actor_user_id=None,
            )
    return signal


def transition_signal_state(
    db: Session,
    *,
    signal: SignalRecord,
    target_state: SignalState,
    reason: str,
    actor_user_id: str | None,
) -> SignalRecord:
    """Enforce controlled signal state transitions and record audit trail."""
    current = SignalState(signal.state)
    if current == target_state:
        return signal
    allowed = ALLOWED_SIGNAL_TRANSITIONS.get(current, set())
    if target_state not in allowed:
        raise ValueError(f"Invalid signal transition from {current.value} to {target_state.value}")

    if target_state == SignalState.BUY_CONDITION_MET:
        suspended, susp_reason = _are_signals_suspended(db)
        if suspended:
            raise ValueError(
                susp_reason or "Cannot activate BUY signal while model signals are suspended."
            )

    prev = signal.state
    signal.state = target_state.value
    signal.recheck_reason = (
        reason
        if target_state in {SignalState.RECHECK_REQUIRED, SignalState.WAIT}
        else signal.recheck_reason
    )
    signal.updated_at = datetime.now(UTC)

    db.add(
        SignalTransition(
            signal_id=signal.signal_id,
            from_state=prev,
            to_state=target_state.value,
            reason=reason,
            actor_user_id=actor_user_id,
        )
    )
    db.flush()

    record_audit_event(
        db,
        action="SIGNAL_TRANSITIONED",
        resource_type="signal",
        resource_id=signal.signal_id,
        actor_user_id=actor_user_id,
        run_scope=signal.run_scope,
        payload_summary={"from": prev, "to": target_state.value, "reason": reason},
    )
    return signal
