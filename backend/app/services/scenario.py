"""Isolated Scenario and Market Shock Engine (strictly decoupled from Baseline)."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Claim,
    ForecastRun,
    Instrument,
    MarketShockEvent,
    MarketSnapshot,
    PaperPortfolio,
    ScenarioRun,
    UserDecision,
)
from app.schemas.enums import (
    FakeDisputeStatus,
    ReturnDefinition,
    RunScope,
    ScenarioStatus,
    SecurityStatus,
)
from app.services.audit import record_audit_event
from app.services.forecast import generate_deterministic_forecast


class ScenarioIsolationError(ValueError):
    """Raised when a scenario attempts invalid claim usage or violates baseline isolation."""


def create_isolated_scenario(
    db: Session,
    *,
    user_id: str,
    name: str,
    baseline_forecast: ForecastRun,
    included_claim_ids: list[str],
    notes: str | None = None,
) -> ScenarioRun:
    """Create a scenario anchored to an immutable baseline forecast & snapshot."""
    if baseline_forecast.run_scope != RunScope.BASELINE.value:
        raise ScenarioIsolationError("Scenarios must start from a BASELINE forecast run.")

    # Validate any included non-baseline claims (cross-user isolation + Stage 2 gate for fake claims)
    for cid in included_claim_ids:
        claim = db.get(Claim, cid)
        if not claim:
            raise ScenarioIsolationError(f"Claim not found: {cid}")
        if claim.user_id is not None and claim.user_id != user_id:
            raise PermissionError("Cannot include another user's private claim in scenario.")
        if claim.security_status in {
            SecurityStatus.BLOCKED.value,
            SecurityStatus.QUARANTINED.value,
        }:
            raise ScenarioIsolationError(
                f"Quarantined/blocked claim {cid} cannot be used in scenario reasoning."
            )
        if claim.fake_dispute_status == FakeDisputeStatus.CONFIRMED_FALSE.value:
            # Verify double confirmation was completed by this user at the current evidence version
            decision = db.scalar(
                select(UserDecision).where(
                    UserDecision.claim_id == cid,
                    UserDecision.user_id == user_id,
                    UserDecision.action == "USE_HYPOTHETICALLY",
                    UserDecision.evidence_version == claim.version,
                    UserDecision.challenge_id.is_not(None),
                )
            )
            if not decision:
                raise ScenarioIsolationError(
                    f"Confirmed-false claim {cid} requires Stage 2 double confirmation before hypothetical use."
                )

    scenario = ScenarioRun(
        user_id=user_id,
        name=name,
        status=ScenarioStatus.ACTIVE.value,
        baseline_forecast_id=baseline_forecast.forecast_id,
        baseline_snapshot_id=baseline_forecast.market_snapshot_id,
        included_claim_ids=included_claim_ids,
        notes=notes,
    )
    db.add(scenario)
    db.flush()

    # Create strictly isolated SCENARIO paper portfolio
    db.add(
        PaperPortfolio(
            user_id=user_id,
            run_scope=RunScope.SCENARIO.value,
            scenario_id=scenario.scenario_id,
            initial_capital=1_000_000.0,
            available_cash=1_000_000.0,
            peak_equity=1_000_000.0,
        )
    )

    inst = db.get(Instrument, baseline_forecast.instrument_id)
    snap = db.get(MarketSnapshot, baseline_forecast.market_snapshot_id)
    if inst and snap:
        scen_forecast = generate_deterministic_forecast(
            db,
            instrument=inst,
            snapshot=snap,
            forecast_horizon=baseline_forecast.forecast_horizon,
            return_definition=ReturnDefinition(baseline_forecast.return_definition),
            run_scope=RunScope.SCENARIO,
            baseline_forecast_id=baseline_forecast.forecast_id,
            scenario_id=scenario.scenario_id,
            user_id=user_id,
            included_claim_ids=included_claim_ids,
        )
        scenario.latest_scenario_forecast_id = scen_forecast.forecast_id

    db.flush()
    record_audit_event(
        db,
        action="SCENARIO_CREATED",
        resource_type="scenario_run",
        resource_id=scenario.scenario_id,
        actor_user_id=user_id,
        run_scope="SCENARIO",
        payload_summary={
            "baseline_forecast_id": baseline_forecast.forecast_id,
            "included_claims": included_claim_ids,
        },
    )
    return scenario


def apply_market_shock(
    db: Session,
    *,
    scenario: ScenarioRun,
    user_id: str,
    shock_name: str,
    price_shock_pct: float,
    volatility_multiplier: float,
    sentiment_delta: float,
    description: str,
) -> tuple[ScenarioRun, ForecastRun]:
    """Apply a Market Shock event strictly inside an active scenario and recompute scenario forecast."""
    if scenario.user_id != user_id:
        raise PermissionError("Access denied: scenario belongs to another user")
    if scenario.status != ScenarioStatus.ACTIVE.value:
        raise ScenarioIsolationError("Cannot apply market shock to an invalidated scenario.")

    shock = MarketShockEvent(
        scenario_id=scenario.scenario_id,
        shock_name=shock_name,
        price_shock_pct=price_shock_pct,
        volatility_multiplier=volatility_multiplier,
        sentiment_delta=sentiment_delta,
        description=description,
    )
    db.add(shock)
    db.flush()

    shocks = list(scenario.shocks_applied or [])
    shocks.append(
        {
            "shock_id": shock.shock_id,
            "shock_name": shock_name,
            "price_shock_pct": price_shock_pct,
            "volatility_multiplier": volatility_multiplier,
            "sentiment_delta": sentiment_delta,
            "description": description,
            "applied_at": datetime.now(UTC).isoformat(),
        }
    )
    scenario.shocks_applied = shocks

    base_fct = db.get(ForecastRun, scenario.baseline_forecast_id)
    snap = db.get(MarketSnapshot, scenario.baseline_snapshot_id)
    inst = db.get(Instrument, base_fct.instrument_id) if base_fct else None
    if not base_fct or not snap or not inst:
        raise ScenarioIsolationError("Baseline forecast or snapshot missing for scenario.")

    # Cumulative shock effects across scenario shocks
    cum_price_shock = sum(float(s["price_shock_pct"]) for s in shocks)
    cum_vol_mult = 1.0
    for s in shocks:
        cum_vol_mult *= float(s["volatility_multiplier"])
    cum_sent_delta = sum(float(s["sentiment_delta"]) for s in shocks)

    scen_forecast = generate_deterministic_forecast(
        db,
        instrument=inst,
        snapshot=snap,
        forecast_horizon=base_fct.forecast_horizon,
        return_definition=ReturnDefinition(base_fct.return_definition),
        run_scope=RunScope.SCENARIO,
        baseline_forecast_id=base_fct.forecast_id,
        scenario_id=scenario.scenario_id,
        user_id=user_id,
        included_claim_ids=list(scenario.included_claim_ids or []),
        price_shock_pct=max(-0.75, min(1.0, cum_price_shock)),
        volatility_multiplier=max(0.5, min(5.0, cum_vol_mult)),
        sentiment_delta=max(-0.8, min(0.8, cum_sent_delta)),
    )
    scenario.latest_scenario_forecast_id = scen_forecast.forecast_id
    scenario.updated_at = datetime.now(UTC)
    db.flush()

    record_audit_event(
        db,
        action="SCENARIO_SHOCK_APPLIED",
        resource_type="scenario_run",
        resource_id=scenario.scenario_id,
        actor_user_id=user_id,
        run_scope="SCENARIO",
        payload_summary={
            "shock_id": shock.shock_id,
            "scenario_forecast_id": scen_forecast.forecast_id,
        },
    )
    return scenario, scen_forecast


def withdraw_scenario_assumption(
    db: Session,
    *,
    scenario: ScenarioRun,
    user_id: str,
    claim_id: str | None,
    reason: str,
) -> ScenarioRun:
    """Withdraw assumption and invalidate dependent scenario while preserving historical records."""
    if scenario.user_id != user_id:
        raise PermissionError("Access denied: scenario belongs to another user")

    scenario.status = ScenarioStatus.INVALIDATED.value
    if claim_id and claim_id in (scenario.included_claim_ids or []):
        scenario.included_claim_ids = [c for c in scenario.included_claim_ids if c != claim_id]
    scenario.notes = f"{scenario.notes or ''}\n[INVALIDATED] {reason}".strip()
    scenario.updated_at = datetime.now(UTC)
    db.flush()

    record_audit_event(
        db,
        action="SCENARIO_INVALIDATED",
        resource_type="scenario_run",
        resource_id=scenario.scenario_id,
        actor_user_id=user_id,
        run_scope="SCENARIO",
        payload_summary={"withdrawn_claim_id": claim_id, "reason": reason},
    )
    return scenario
