"""Shared ORM-to-Pydantic serialization helpers."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    AgentMessage,
    AnalysisJob,
    Claim,
    ForecastRun,
    MarketSnapshot,
    PaperPortfolio,
    PaperTrade,
    ScanRun,
    ScenarioRun,
    SignalRecord,
)
from app.schemas.api import (
    AgentArgumentOut,
    ClaimEvidenceOut,
    ClaimOut,
    ForecastOut,
    MarketDataRecordOut,
    PaperPortfolioOut,
    PaperPositionOut,
    PaperTradeOut,
    ScanCandidateOut,
    ScanCoverageOut,
    ScanResultOut,
    ScenarioOut,
    SignalOut,
)
from app.schemas.enums import (
    AgentRole,
    FactualStatus,
    FakeDisputeStatus,
    JobStatus,
    MarketSessionStatus,
    ReturnDefinition,
    RunScope,
    ScanOutcomeStatus,
    ScenarioStatus,
    SecurityStatus,
    SignalState,
    TradeExecutionStatus,
    TradeSide,
)
from app.services.paper_trading import compute_portfolio_valuation


def serialize_market_snapshot(snap: MarketSnapshot) -> MarketDataRecordOut:
    now = datetime.now(UTC)
    event_ts = (
        snap.event_time.replace(tzinfo=UTC) if snap.event_time.tzinfo is None else snap.event_time
    )
    freshness = max(0.0, (now - event_ts).total_seconds())
    return MarketDataRecordOut(
        snapshot_id=snap.snapshot_id,
        instrument_id=snap.instrument_id,
        company_id=snap.company_id,
        exchange=snap.exchange,
        ticker=snap.ticker,
        isin=snap.isin,
        provider=snap.provider,
        source_url=snap.source_url,
        event_time=snap.event_time,
        published_at=snap.published_at,
        updated_at=snap.updated_at,
        fetched_at=snap.fetched_at,
        timestamp_utc=snap.timestamp_utc,
        currency=snap.currency,
        raw_price=snap.raw_price,
        adjusted_price=snap.adjusted_price,
        adjustment_basis=snap.adjustment_basis,
        volume=snap.volume,
        corporate_action_id=snap.corporate_action_id,
        source_version=snap.source_version,
        is_cached_fallback=snap.is_cached_fallback,
        market_session_status=MarketSessionStatus(snap.market_session_status),
        is_halted=snap.is_halted,
        circuit_limit_hit=snap.circuit_limit_hit,
        data_freshness_seconds=round(freshness, 2),
        avg_daily_volume_20d=snap.avg_daily_volume_20d,
        volatility_annualized=snap.volatility_annualized,
    )


def serialize_claim(claim: Claim) -> ClaimOut:
    evidences_out: list[ClaimEvidenceOut] = []
    indep_sources: set[str] = set()
    for ev in claim.evidences:
        src = ev.source
        origin_id = src.original_source_id or src.source_id
        if ev.is_independent_source or src.original_source_id is not None:
            indep_sources.add(origin_id)
        evidences_out.append(
            ClaimEvidenceOut(
                evidence_id=ev.evidence_id,
                source_id=ev.source_id,
                source_version_id=ev.source_version_id,
                source_url=src.canonical_url,
                publisher_identity=src.publisher_identity,
                is_independent_source=ev.is_independent_source,
                syndicated_from_source_id=src.original_source_id,
                stance=ev.stance,
                exact_passage=ev.exact_passage,
                published_at=ev.published_at,
                fetched_at=ev.fetched_at,
            )
        )

    return ClaimOut(
        claim_id=claim.claim_id,
        instrument_id=claim.instrument_id,
        user_id=claim.user_id,
        claim_text=claim.claim_text,
        factual_status=FactualStatus(claim.factual_status),
        fake_dispute_status=FakeDisputeStatus(claim.fake_dispute_status),
        security_status=SecurityStatus(claim.security_status),
        evidence_confidence=claim.evidence_confidence,
        user_confidence=claim.user_confidence,
        version=claim.version,
        independent_source_count=len(indep_sources),
        total_source_count=len(evidences_out),
        contradiction_reason=claim.contradiction_reason,
        security_notes=claim.security_notes,
        event_time=claim.event_time,
        published_at=claim.published_at,
        updated_at=claim.updated_at,
        fetched_at=claim.fetched_at,
        evidences=evidences_out,
    )


def serialize_forecast(db: Session, forecast: ForecastRun) -> ForecastOut:
    msgs = list(
        db.scalars(
            select(AgentMessage)
            .where(AgentMessage.forecast_id == forecast.forecast_id)
            .order_by(AgentMessage.timestamp_utc.asc())
        ).all()
    )
    debate = [
        AgentArgumentOut(
            message_id=m.message_id,
            agent_identity=m.agent_identity,
            authorized_role=AgentRole(m.authorized_role),
            timestamp_utc=m.timestamp_utc,
            schema_version=m.schema_version,
            evidence_ids=m.evidence_ids,
            summary=m.payload_json.get("summary", ""),
            key_points=m.payload_json.get("key_points", []),
            risk_flags=m.payload_json.get("risk_flags", []),
        )
        for m in msgs
    ]
    return ForecastOut(
        forecast_id=forecast.forecast_id,
        run_scope=RunScope(forecast.run_scope),
        baseline_forecast_id=forecast.baseline_forecast_id,
        scenario_id=forecast.scenario_id,
        instrument_id=forecast.instrument_id,
        ticker=forecast.ticker,
        starting_price=forecast.starting_price,
        price_timestamp=forecast.price_timestamp,
        return_definition=ReturnDefinition(forecast.return_definition),
        forecast_horizon=forecast.forecast_horizon,
        benchmark=forecast.benchmark,
        expected_return=forecast.expected_return,
        lower_estimate=forecast.lower_estimate,
        central_estimate=forecast.central_estimate,
        upper_estimate=forecast.upper_estimate,
        downside_estimate=forecast.downside_estimate,
        forecast_uncertainty=forecast.forecast_uncertainty,
        probability_positive=forecast.probability_positive,
        transaction_cost_assumptions=forecast.transaction_cost_assumptions,
        evidence_ids=forecast.evidence_ids,
        market_snapshot_id=forecast.market_snapshot_id,
        model_version=forecast.model_version,
        formula_version=forecast.formula_version,
        generated_at=forecast.generated_at,
        calibration_notice=forecast.calibration_notice,
        simple_explanation=forecast.simple_explanation,
        projected_series=forecast.projected_series,
        agent_debate=debate,
    )


def serialize_scan(db: Session, scan: ScanRun) -> ScanResultOut:
    job = db.get(AnalysisJob, scan.job_id)
    job_status = JobStatus(job.status) if job else JobStatus.COMPLETED
    candidates = [ScanCandidateOut.model_validate(c) for c in (scan.candidates_json or [])]
    winner = next((c for c in candidates if c.instrument_id == scan.winner_instrument_id), None)
    risk_alt = next(
        (c for c in candidates if c.instrument_id == scan.risk_adjusted_instrument_id), None
    )
    parsed_ts = {
        k: datetime.fromisoformat(v) if isinstance(v, str) else v
        for k, v in (scan.data_timestamps or {}).items()
    }
    coverage = ScanCoverageOut(
        scan_id=scan.scan_id,
        total_eligible=scan.total_eligible,
        scanned_count=scan.scanned_count,
        analyzed_count=scan.analyzed_count,
        excluded_count=scan.excluded_count,
        exclusion_reasons=scan.exclusion_reasons or {},
        data_timestamps=parsed_ts,
        forecast_horizon=scan.forecast_horizon,
        ranking_criteria=scan.ranking_criteria,
        risk_summary=scan.risk_summary,
    )
    return ScanResultOut(
        scan_id=scan.scan_id,
        job_id=scan.job_id,
        status=job_status,
        outcome_status=ScanOutcomeStatus(scan.outcome_status) if scan.outcome_status else None,
        forecast_horizon=scan.forecast_horizon,
        winner=winner,
        risk_adjusted_alternative=risk_alt,
        candidates=candidates,
        coverage=coverage,
        started_at=scan.started_at,
        completed_at=scan.completed_at,
    )


def serialize_signal(sig: SignalRecord) -> SignalOut:
    return SignalOut(
        signal_id=sig.signal_id,
        instrument_id=sig.instrument_id,
        ticker=sig.ticker,
        forecast_id=sig.forecast_id,
        run_scope=RunScope(sig.run_scope),
        scenario_id=sig.scenario_id,
        state=SignalState(sig.state),
        entry_conditions=sig.entry_conditions,
        eligible_entry_min=sig.eligible_entry_min,
        eligible_entry_max=sig.eligible_entry_max,
        profit_target=sig.profit_target,
        risk_threshold=sig.risk_threshold,
        thesis_invalidation=sig.thesis_invalidation,
        forecast_expiry=sig.forecast_expiry,
        estimated_quantity=sig.estimated_quantity,
        estimated_gross_return=sig.estimated_gross_return,
        estimated_net_return=sig.estimated_net_return,
        recheck_reason=sig.recheck_reason,
        updated_at=sig.updated_at,
    )


def serialize_scenario(scen: ScenarioRun) -> ScenarioOut:
    return ScenarioOut(
        scenario_id=scen.scenario_id,
        user_id=scen.user_id,
        name=scen.name,
        status=ScenarioStatus(scen.status),
        baseline_forecast_id=scen.baseline_forecast_id,
        baseline_snapshot_id=scen.baseline_snapshot_id,
        included_claim_ids=list(scen.included_claim_ids or []),
        latest_scenario_forecast_id=scen.latest_scenario_forecast_id,
        shocks_applied=list(scen.shocks_applied or []),
        created_at=scen.created_at,
        updated_at=scen.updated_at,
    )


def serialize_portfolio(db: Session, portfolio: PaperPortfolio) -> PaperPortfolioOut:
    equity, dd, pos_views = compute_portfolio_valuation(db, portfolio)
    return PaperPortfolioOut(
        portfolio_id=portfolio.portfolio_id,
        user_id=portfolio.user_id,
        run_scope=RunScope(portfolio.run_scope),
        scenario_id=portfolio.scenario_id,
        initial_capital=portfolio.initial_capital,
        available_cash=portfolio.available_cash,
        total_equity=equity,
        drawdown_pct=dd,
        positions=[PaperPositionOut.model_validate(p) for p in pos_views],
    )


def serialize_trade(trade: PaperTrade) -> PaperTradeOut:
    return PaperTradeOut(
        trade_id=trade.trade_id,
        portfolio_id=trade.portfolio_id,
        instrument_id=trade.instrument_id,
        ticker=trade.ticker,
        side=TradeSide(trade.side),
        requested_quantity=trade.requested_quantity,
        executed_quantity=trade.executed_quantity,
        execution_status=TradeExecutionStatus(trade.execution_status),
        reference_price=trade.reference_price,
        execution_price=trade.execution_price,
        estimated_fees_and_taxes=trade.estimated_fees_and_taxes,
        slippage_cost=trade.slippage_cost,
        spread_cost=trade.spread_cost,
        rejection_reason=trade.rejection_reason,
        execution_assumptions=trade.execution_assumptions,
        executed_at=trade.executed_at,
    )
