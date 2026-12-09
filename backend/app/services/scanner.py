"""One-click baseline maximum potential-return Indian stock scanner."""

from collections import Counter
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AnalysisJob, Instrument, ScanRun
from app.schemas.enums import JobStatus, ReturnDefinition, RunScope, ScanOutcomeStatus
from app.services.agents import filter_claims_for_scope
from app.services.audit import record_audit_event
from app.services.forecast import generate_deterministic_forecast
from app.services.market_data import capture_market_snapshot, seed_instruments_if_empty
from app.services.signals import create_or_update_signal_from_forecast
from app.services.verification import seed_verified_claims_for_instrument

MIN_ADV_LIQUIDITY = 500_000
MIN_QUALIFYING_NET_RETURN = 0.005
SELECTION_BIAS_HAIRCUT = 0.90  # Conservative shrinkage on top-ranked expected return


def execute_baseline_scan(
    db: Session,
    *,
    user_id: str | None,
    forecast_horizon: str = "30D",
    universe_filter: str = "ALL",
    idempotency_key: str | None = None,
) -> tuple[ScanRun, AnalysisJob]:
    """Execute full one-click baseline scan across eligible Indian equities."""
    seed_instruments_if_empty(db)
    now = datetime.now(UTC)

    job = AnalysisJob(
        job_type="BASELINE_SCAN",
        user_id=user_id,
        status=JobStatus.RUNNING.value,
        idempotency_key=idempotency_key,
        started_at=now,
    )
    db.add(job)
    db.flush()

    instruments = list(db.scalars(select(Instrument).order_by(Instrument.ticker.asc())).all())
    if universe_filter and universe_filter.upper() != "ALL":
        instruments = [i for i in instruments if i.sector.upper() == universe_filter.upper()]

    total_eligible = len(instruments)
    scanned_count = 0
    analyzed_count = 0
    excluded_reasons: Counter[str] = Counter()
    candidates: list[dict[str, Any]] = []
    data_timestamps: dict[str, str] = {}

    qualifying: list[tuple[dict[str, Any], Any, Any]] = []

    for inst in instruments:
        scanned_count += 1
        if inst.status != "ACTIVE" or inst.delisted_at is not None:
            reason = f"INSTRUMENT_{inst.status}"
            excluded_reasons[reason] += 1
            candidates.append(
                {
                    "instrument_id": inst.instrument_id,
                    "ticker": inst.ticker,
                    "company_name": inst.company_name,
                    "sector": inst.sector,
                    "excluded": True,
                    "exclusion_reason": reason,
                }
            )
            continue

        try:
            snapshot = capture_market_snapshot(db, inst)
        except Exception:
            excluded_reasons["MARKET_DATA_UNAVAILABLE"] += 1
            candidates.append(
                {
                    "instrument_id": inst.instrument_id,
                    "ticker": inst.ticker,
                    "company_name": inst.company_name,
                    "sector": inst.sector,
                    "excluded": True,
                    "exclusion_reason": "MARKET_DATA_UNAVAILABLE",
                }
            )
            continue

        data_timestamps[inst.ticker] = snapshot.event_time.isoformat()

        if snapshot.is_halted or snapshot.circuit_limit_hit:
            reason = "HALTED_OR_CIRCUIT_LIMIT"
            excluded_reasons[reason] += 1
            candidates.append(
                {
                    "instrument_id": inst.instrument_id,
                    "ticker": inst.ticker,
                    "company_name": inst.company_name,
                    "sector": inst.sector,
                    "excluded": True,
                    "exclusion_reason": reason,
                }
            )
            continue

        if snapshot.avg_daily_volume_20d < MIN_ADV_LIQUIDITY:
            reason = "INSUFFICIENT_LIQUIDITY"
            excluded_reasons[reason] += 1
            candidates.append(
                {
                    "instrument_id": inst.instrument_id,
                    "ticker": inst.ticker,
                    "company_name": inst.company_name,
                    "sector": inst.sector,
                    "excluded": True,
                    "exclusion_reason": reason,
                }
            )
            continue

        seed_verified_claims_for_instrument(db, inst)
        baseline_claims = filter_claims_for_scope(
            db, instrument_id=inst.instrument_id, run_scope=RunScope.BASELINE
        )
        if not baseline_claims:
            reason = "INSUFFICIENT_VERIFIED_EVIDENCE"
            excluded_reasons[reason] += 1
            candidates.append(
                {
                    "instrument_id": inst.instrument_id,
                    "ticker": inst.ticker,
                    "company_name": inst.company_name,
                    "sector": inst.sector,
                    "excluded": True,
                    "exclusion_reason": reason,
                }
            )
            continue

        forecast = generate_deterministic_forecast(
            db,
            instrument=inst,
            snapshot=snapshot,
            forecast_horizon=forecast_horizon,
            return_definition=ReturnDefinition.TOTAL_RETURN,
            run_scope=RunScope.BASELINE,
            user_id=user_id,
        )
        analyzed_count += 1

        # Shrink top-line return estimate to adjust for multi-stock selection bias
        shrunk_return = round(forecast.expected_return * SELECTION_BIAS_HAIRCUT, 5)
        risk_adj = round(shrunk_return / max(0.02, abs(forecast.downside_estimate)), 4)

        cand = {
            "instrument_id": inst.instrument_id,
            "ticker": inst.ticker,
            "company_name": inst.company_name,
            "sector": inst.sector,
            "forecast_id": forecast.forecast_id,
            "expected_net_return": shrunk_return,
            "downside_estimate": forecast.downside_estimate,
            "risk_adjusted_score": risk_adj,
            "excluded": False,
            "exclusion_reason": None,
        }
        candidates.append(cand)
        if shrunk_return >= MIN_QUALIFYING_NET_RETURN and forecast.probability_positive >= 0.52:
            qualifying.append((cand, forecast, snapshot))

    excluded_count = sum(excluded_reasons.values())
    if qualifying:
        by_return = sorted(
            qualifying, key=lambda item: item[0]["expected_net_return"], reverse=True
        )
        by_risk = sorted(qualifying, key=lambda item: item[0]["risk_adjusted_score"], reverse=True)
        winner_cand, winner_fct, winner_snap = by_return[0]
        risk_cand, risk_fct, risk_snap = by_risk[0]

        create_or_update_signal_from_forecast(
            db, forecast=winner_fct, snapshot=winner_snap, user_id=user_id
        )
        if risk_cand["instrument_id"] != winner_cand["instrument_id"]:
            create_or_update_signal_from_forecast(
                db, forecast=risk_fct, snapshot=risk_snap, user_id=user_id
            )

        outcome = ScanOutcomeStatus.OPPORTUNITY_FOUND
        winner_id = winner_cand["instrument_id"]
        risk_id = risk_cand["instrument_id"]
    else:
        outcome = ScanOutcomeStatus.NO_RELIABLE_OPPORTUNITY
        winner_id = None
        risk_id = None

    completed_at = datetime.now(UTC)
    job.status = JobStatus.COMPLETED.value
    job.completed_at = completed_at

    scan = ScanRun(
        job_id=job.job_id,
        user_id=user_id,
        forecast_horizon=forecast_horizon,
        outcome_status=outcome.value,
        winner_instrument_id=winner_id,
        risk_adjusted_instrument_id=risk_id,
        total_eligible=total_eligible,
        scanned_count=scanned_count,
        analyzed_count=analyzed_count,
        excluded_count=excluded_count,
        exclusion_reasons=dict(excluded_reasons),
        data_timestamps=data_timestamps,
        ranking_criteria=(
            "Baseline-only verified claims, deterministic net total return after fees/spread/slippage, "
            "with 10% selection-bias shrinkage and downside-adjusted ranking."
        ),
        risk_summary=(
            f"Evaluated {analyzed_count}/{total_eligible} instruments; excluded {excluded_count} "
            f"for status, halt/circuit, liquidity (<{MIN_ADV_LIQUIDITY:,} ADV), or missing verified evidence."
        ),
        candidates_json=candidates,
        started_at=now,
        completed_at=completed_at,
    )
    db.add(scan)
    db.flush()

    record_audit_event(
        db,
        action="BASELINE_SCAN_COMPLETED",
        resource_type="scan_run",
        resource_id=scan.scan_id,
        actor_user_id=user_id,
        run_scope="BASELINE",
        payload_summary={
            "outcome_status": outcome.value,
            "winner": winner_id,
            "risk_adjusted": risk_id,
            "analyzed": analyzed_count,
        },
    )
    return scan, job
