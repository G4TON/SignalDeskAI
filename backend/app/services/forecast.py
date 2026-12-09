"""Deterministic financial forecast calculation engine."""

import math
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    ForecastRun,
    Instrument,
    MarketSnapshot,
    ModelReliabilitySnapshot,
)
from app.schemas.enums import ReturnDefinition, RunScope
from app.services.agents import (
    filter_claims_for_scope,
    persist_agent_messages,
    run_multi_agent_research,
)
from app.services.audit import record_audit_event

HORIZON_DAYS: dict[str, int] = {"7D": 7, "30D": 30, "90D": 90}

# Deterministic Indian retail delivery transaction cost model (round-trip)
DEFAULT_COST_ASSUMPTIONS: dict[str, float] = {
    "brokerage_pct": 0.0005,  # 0.05% (discount broker cap / zero-brokerage buffer)
    "stt_pct": 0.0020,  # 0.1% buy + 0.1% sell delivery STT
    "exchange_txn_pct": 0.000065,
    "sebi_turnover_pct": 0.000002,
    "stamp_duty_pct": 0.00015,
    "gst_on_charges_pct": 0.0001,
    "estimated_slippage_pct": 0.0008,
}


def _normal_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def compute_round_trip_cost_ratio(spread_bps: float) -> tuple[float, dict[str, Any]]:
    """Compute deterministic round-trip transaction cost ratio including spread and taxes."""
    spread_pct = spread_bps / 10_000.0
    fixed_charges = sum(DEFAULT_COST_ASSUMPTIONS.values())
    total_cost_ratio = round(fixed_charges + spread_pct, 6)
    assumptions = {
        **DEFAULT_COST_ASSUMPTIONS,
        "bid_ask_spread_pct": round(spread_pct, 6),
        "total_round_trip_cost_pct": total_cost_ratio,
    }
    return total_cost_ratio, assumptions


def generate_deterministic_forecast(
    db: Session,
    *,
    instrument: Instrument,
    snapshot: MarketSnapshot,
    forecast_horizon: str = "30D",
    return_definition: ReturnDefinition = ReturnDefinition.TOTAL_RETURN,
    run_scope: RunScope = RunScope.BASELINE,
    baseline_forecast_id: str | None = None,
    scenario_id: str | None = None,
    user_id: str | None = None,
    included_claim_ids: list[str] | None = None,
    price_shock_pct: float = 0.0,
    volatility_multiplier: float = 1.0,
    sentiment_delta: float = 0.0,
) -> ForecastRun:
    """Compute a deterministic, reproducible, evidence-traced forecast run."""
    if forecast_horizon not in HORIZON_DAYS:
        raise ValueError(f"Unsupported forecast horizon: {forecast_horizon}")
    if snapshot.adjusted_price <= 0:
        raise ValueError("Starting price must be strictly positive")
    if run_scope == RunScope.SCENARIO and not baseline_forecast_id:
        raise ValueError("Scenario forecast must reference a baseline_forecast_id")

    settings = get_settings()
    days = HORIZON_DAYS[forecast_horizon]
    t_years = days / 252.0

    claims = filter_claims_for_scope(
        db,
        instrument_id=instrument.instrument_id,
        run_scope=run_scope,
        included_claim_ids=included_claim_ids,
    )
    messages, agent_metrics = run_multi_agent_research(
        db,
        instrument=instrument,
        snapshot=snapshot,
        claims=claims,
        run_scope=run_scope,
    )

    # Starting price incorporates scenario market shock only inside SCENARIO scope
    base_price = float(snapshot.adjusted_price)
    effective_start_price = round(
        max(
            0.01, base_price * (1.0 + (price_shock_pct if run_scope == RunScope.SCENARIO else 0.0))
        ),
        2,
    )
    eff_vol = max(
        0.05,
        snapshot.volatility_annualized
        * (volatility_multiplier if run_scope == RunScope.SCENARIO else 1.0),
    )

    # Deterministic expected return formula:
    # Base annualized equity risk-premium drift (8.5%) + evidence-weighted agent tilt (up to +/- 14% ann.)
    # + dividend yield (only in TOTAL_RETURN, distinguishing PRICE_RETURN vs TOTAL_RETURN!)
    evidence_tilt = agent_metrics["evidence_weighted_tilt"] + (
        sentiment_delta if run_scope == RunScope.SCENARIO else 0.0
    )
    annual_price_drift = 0.085 + 0.14 * max(-1.0, min(1.0, evidence_tilt))
    div_component = (
        snapshot.dividend_yield if return_definition == ReturnDefinition.TOTAL_RETURN else 0.0
    )
    gross_expected_return = (annual_price_drift + div_component) * t_years

    cost_ratio, cost_assumptions = compute_round_trip_cost_ratio(snapshot.bid_ask_spread_bps)
    net_expected_return = gross_expected_return - cost_ratio

    # Horizon uncertainty scaled by sqrt(T) and dampened/widened by evidence quality
    evidence_penalty = 1.0 + 0.35 * (1.0 - agent_metrics["evidence_quality_score"])
    sigma_horizon = eff_vol * math.sqrt(t_years) * evidence_penalty

    lower_est = round(net_expected_return - 1.2816 * sigma_horizon, 5)
    central_est = round(net_expected_return, 5)
    upper_est = round(net_expected_return + 1.2816 * sigma_horizon, 5)
    downside_est = round(net_expected_return - 1.6449 * sigma_horizon, 5)

    # Probability of positive net return under normal return approximation
    z_score = net_expected_return / max(sigma_horizon, 1e-4)
    prob_positive = round(max(0.02, min(0.98, _normal_cdf(z_score))), 4)

    # Check calibration status from reliability snapshot
    latest_rel = db.scalar(
        select(ModelReliabilitySnapshot)
        .order_by(ModelReliabilitySnapshot.evaluated_at.desc())
        .limit(1)
    )
    if latest_rel and latest_rel.is_calibrated:
        calibration_notice = (
            f"Historical interval coverage tested at {latest_rel.interval_coverage_rate:.1%} "
            f"over {latest_rel.evaluated_forecasts} out-of-sample forecast(s)."
        )
    else:
        calibration_notice = (
            "Model uncertainty intervals are uncalibrated analytical estimates; historical out-of-sample "
            "coverage has not yet reached validation threshold."
        )

    # Build projected price trajectory points for frontend chart
    steps = min(days, 10)
    projected_series: list[dict[str, Any]] = []
    now = datetime.now(UTC)
    for i in range(steps + 1):
        frac = i / steps
        day_offset = round(days * frac)
        scale = math.sqrt(frac) if frac > 0 else 0.0
        central_p = effective_start_price * (1.0 + central_est * frac)
        lower_p = effective_start_price * (
            1.0 + central_est * frac - 1.2816 * sigma_horizon * scale
        )
        upper_p = effective_start_price * (
            1.0 + central_est * frac + 1.2816 * sigma_horizon * scale
        )
        downside_p = effective_start_price * (
            1.0 + central_est * frac - 1.6449 * sigma_horizon * scale
        )
        projected_series.append(
            {
                "day_offset": day_offset,
                "date_label": (now + timedelta(days=day_offset)).strftime("%Y-%m-%d"),
                "lower_price": round(max(0.01, lower_p), 2),
                "central_price": round(max(0.01, central_p), 2),
                "upper_price": round(max(0.01, upper_p), 2),
                "downside_price": round(max(0.01, downside_p), 2),
            }
        )

    evidence_ids = sorted({eid for m in messages for eid in m.evidence_ids})
    simple_explanation = (
        f"For {instrument.company_name} ({instrument.ticker}), our research reviewed {len(claims)} "
        f"verified claim(s) starting from ₹{effective_start_price:,.2f}. Over {forecast_horizon}, the deterministic "
        f"model estimates a net {return_definition.value.lower().replace('_', ' ')} of {central_est:+.2%} "
        f"(after ~{cost_ratio:.2%} estimated fees, taxes, and slippage), with an estimated {prob_positive:.0%} "
        f"chance of finishing positive and a downside risk bound of {downside_est:+.2%}. "
        f"This is educational paper-trading research, not investment advice."
    )

    forecast = ForecastRun(
        run_scope=run_scope.value,
        baseline_forecast_id=baseline_forecast_id,
        scenario_id=scenario_id,
        user_id=user_id,
        instrument_id=instrument.instrument_id,
        ticker=instrument.ticker,
        starting_price=effective_start_price,
        price_timestamp=snapshot.event_time,
        return_definition=return_definition.value,
        forecast_horizon=forecast_horizon,
        benchmark="NIFTY 50",
        expected_return=central_est,
        lower_estimate=lower_est,
        central_estimate=central_est,
        upper_estimate=upper_est,
        downside_estimate=downside_est,
        forecast_uncertainty=round(sigma_horizon, 5),
        probability_positive=prob_positive,
        transaction_cost_assumptions=cost_assumptions,
        evidence_ids=evidence_ids,
        market_snapshot_id=snapshot.snapshot_id,
        model_version=settings.model_version,
        formula_version=settings.formula_version,
        calibration_notice=calibration_notice,
        simple_explanation=simple_explanation,
        projected_series=projected_series,
        generated_at=now,
    )
    db.add(forecast)
    db.flush()

    persist_agent_messages(
        db, forecast_id=forecast.forecast_id, run_scope=run_scope, messages=messages
    )
    record_audit_event(
        db,
        action="FORECAST_GENERATED",
        resource_type="forecast_run",
        resource_id=forecast.forecast_id,
        actor_user_id=user_id,
        run_scope=run_scope.value,
        payload_summary={
            "instrument_id": instrument.instrument_id,
            "horizon": forecast_horizon,
            "expected_return": central_est,
            "snapshot_id": snapshot.snapshot_id,
        },
    )
    return forecast
