"""Canonical API request and response schemas for SignalDesk AI."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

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
    UserDecisionAction,
)


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail
    request_id: str | None = None
    timestamp_utc: datetime


# ---------------------------------------------------------------------------
# Auth & User
# ---------------------------------------------------------------------------
class UserRegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=1, max_length=120)

    @field_validator("email")
    @classmethod
    def validate_email_shape(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@", 1)[1]:
            raise ValueError("Invalid email address format")
        return cleaned


class UserLoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=8, max_length=128)


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: str
    email: str
    full_name: str
    is_active: bool
    created_at: datetime


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in_seconds: int
    user: UserPublic


# ---------------------------------------------------------------------------
# Health & Reliability
# ---------------------------------------------------------------------------
class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    database_ok: bool
    model_version: str
    formula_version: str
    signals_suspended: bool
    timestamp_utc: datetime


class ModelReliabilityResponse(BaseModel):
    model_version: str
    formula_version: str
    evaluated_forecasts: int
    directional_accuracy: float | None
    mean_absolute_error: float | None
    interval_coverage_rate: float | None
    benchmark_excess_return: float | None
    drift_score: float
    is_calibrated: bool
    signals_suspended: bool
    suspension_reason: str | None
    evaluated_at: datetime


class OutcomeEvaluationRequest(BaseModel):
    forecast_id: str
    realized_price: float = Field(..., gt=0)
    benchmark_return: float
    realized_at: datetime


# ---------------------------------------------------------------------------
# Market Data & Instruments
# ---------------------------------------------------------------------------
class InstrumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    instrument_id: str
    company_id: str
    exchange: str
    ticker: str
    isin: str
    company_name: str
    sector: str
    status: str
    previous_tickers: list[str] = Field(default_factory=list)
    delisted_at: datetime | None = None


class MarketDataRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    snapshot_id: str
    instrument_id: str
    company_id: str
    exchange: str
    ticker: str
    isin: str
    provider: str
    source_url: str
    event_time: datetime
    published_at: datetime
    updated_at: datetime
    fetched_at: datetime
    timestamp_utc: datetime
    currency: str
    raw_price: float = Field(..., gt=0)
    adjusted_price: float = Field(..., gt=0)
    adjustment_basis: str
    volume: int = Field(..., ge=0)
    corporate_action_id: str | None = None
    source_version: str
    is_cached_fallback: bool
    market_session_status: MarketSessionStatus
    is_halted: bool
    circuit_limit_hit: bool
    data_freshness_seconds: float
    avg_daily_volume_20d: int
    volatility_annualized: float


# ---------------------------------------------------------------------------
# Claims, Evidence, Verification & Double Confirmation
# ---------------------------------------------------------------------------
class ClaimSubmitRequest(BaseModel):
    instrument_id: str
    source_url: str | None = Field(default=None, max_length=2048)
    publisher_name: str | None = Field(default=None, max_length=200)
    title: str | None = Field(default=None, max_length=300)
    content: str = Field(..., min_length=5, max_length=50000)
    published_at: datetime | None = None
    acknowledge_no_confidential_info: bool = Field(
        default=False,
        description=(
            "User confirms submission does not contain confidential or unauthorized insider info."
        ),
    )


class ClaimEvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    evidence_id: str
    source_id: str
    source_version_id: str
    source_url: str
    publisher_identity: str
    is_independent_source: bool
    syndicated_from_source_id: str | None = None
    stance: str
    exact_passage: str
    published_at: datetime
    fetched_at: datetime


class ClaimOut(BaseModel):
    claim_id: str
    instrument_id: str
    user_id: str | None
    claim_text: str
    factual_status: FactualStatus
    fake_dispute_status: FakeDisputeStatus
    security_status: SecurityStatus
    evidence_confidence: float = Field(..., ge=0.0, le=1.0)
    user_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    version: int
    independent_source_count: int
    total_source_count: int
    contradiction_reason: str | None = None
    security_notes: str | None = None
    event_time: datetime | None = None
    published_at: datetime | None = None
    updated_at: datetime
    fetched_at: datetime
    evidences: list[ClaimEvidenceOut] = Field(default_factory=list)


class ClaimSubmissionResponse(BaseModel):
    confidentiality_warning: str
    claims: list[ClaimOut]
    quarantined_count: int


class ClaimVerifyRequest(BaseModel):
    source_url: str | None = Field(default=None, max_length=2048)
    publisher_name: str | None = Field(default=None, max_length=200)
    evidence_passage: str = Field(..., min_length=5, max_length=10000)
    stance: str = Field(..., pattern="^(SUPPORTS|CONTRADICTS|OFFICIAL_DENIAL|DISPUTED)$")
    conclusive_falsity_proven: bool = False


class UserDecisionRequest(BaseModel):
    action: UserDecisionAction
    user_confidence: float = Field(..., ge=0.0, le=1.0)
    rationale: str | None = Field(default=None, max_length=1000)


class UserDecisionResponse(BaseModel):
    decision_id: str
    claim_id: str
    action: UserDecisionAction
    factual_status: FactualStatus
    evidence_confidence: float
    user_confidence: float
    baseline_excluded: bool = True
    confidentiality_warning: str
    decided_at: datetime


class ConfirmPrepareResponse(BaseModel):
    claim_id: str
    original_claim_text: str
    factual_status: FactualStatus
    fake_dispute_status: FakeDisputeStatus
    contradiction_or_falsity_reason: str
    evidence_version: int
    original_evidence: list[ClaimEvidenceOut]
    challenge_token: str
    challenge_expires_at: datetime
    available_actions: list[str]
    disclaimer: str


class ConfirmCompleteRequest(BaseModel):
    challenge_token: str = Field(..., min_length=16, max_length=256)
    evidence_version: int = Field(..., ge=1)
    proceed_hypothetically: bool
    explicit_acknowledgement: bool
    user_confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class ConfirmCompleteResponse(BaseModel):
    decision_id: str
    claim_id: str
    proceed_hypothetically: bool
    recorded_at: datetime
    evidence_version: int
    baseline_unaffected: bool = True
    message: str


class EvidenceOverviewResponse(BaseModel):
    instrument_id: str
    claims: list[ClaimOut]
    independent_sources_count: int
    syndicated_copies_count: int
    retrieved_at: datetime


# ---------------------------------------------------------------------------
# Multi-Agent Debate & Forecast
# ---------------------------------------------------------------------------
class AgentArgumentOut(BaseModel):
    message_id: str
    agent_identity: str
    authorized_role: AgentRole
    timestamp_utc: datetime
    schema_version: str
    evidence_ids: list[str]
    summary: str
    key_points: list[str]
    risk_flags: list[str] = Field(default_factory=list)


class ForecastPoint(BaseModel):
    day_offset: int
    date_label: str
    lower_price: float
    central_price: float
    upper_price: float
    downside_price: float


class ForecastOut(BaseModel):
    forecast_id: str
    run_scope: RunScope
    baseline_forecast_id: str | None = None
    scenario_id: str | None = None
    instrument_id: str
    ticker: str
    starting_price: float = Field(..., gt=0)
    price_timestamp: datetime
    return_definition: ReturnDefinition
    forecast_horizon: str
    benchmark: str
    expected_return: float
    lower_estimate: float
    central_estimate: float
    upper_estimate: float
    downside_estimate: float
    forecast_uncertainty: float
    probability_positive: float = Field(..., ge=0.0, le=1.0)
    transaction_cost_assumptions: dict[str, Any]
    evidence_ids: list[str]
    market_snapshot_id: str
    model_version: str
    formula_version: str
    generated_at: datetime
    calibration_notice: str
    simple_explanation: str
    projected_series: list[ForecastPoint]
    agent_debate: list[AgentArgumentOut]


class ForecastRerunRequest(BaseModel):
    forecast_horizon: str = Field(default="30D", pattern="^(7D|30D|90D)$")
    scenario_id: str | None = None
    return_definition: ReturnDefinition = ReturnDefinition.TOTAL_RETURN


# ---------------------------------------------------------------------------
# Stock Scanner
# ---------------------------------------------------------------------------
class ScanStartRequest(BaseModel):
    forecast_horizon: str = Field(default="30D", pattern="^(7D|30D|90D)$")
    universe_filter: str = Field(default="ALL", max_length=64)


class ScanCandidateOut(BaseModel):
    instrument_id: str
    ticker: str
    company_name: str
    sector: str
    forecast_id: str | None = None
    expected_net_return: float | None = None
    downside_estimate: float | None = None
    risk_adjusted_score: float | None = None
    excluded: bool = False
    exclusion_reason: str | None = None


class ScanCoverageOut(BaseModel):
    scan_id: str
    total_eligible: int
    scanned_count: int
    analyzed_count: int
    excluded_count: int
    exclusion_reasons: dict[str, int]
    data_timestamps: dict[str, datetime]
    forecast_horizon: str
    ranking_criteria: str
    risk_summary: str


class ScanResultOut(BaseModel):
    scan_id: str
    job_id: str
    status: JobStatus
    outcome_status: ScanOutcomeStatus | None = None
    forecast_horizon: str
    winner: ScanCandidateOut | None = None
    risk_adjusted_alternative: ScanCandidateOut | None = None
    candidates: list[ScanCandidateOut]
    coverage: ScanCoverageOut
    started_at: datetime
    completed_at: datetime | None = None


# ---------------------------------------------------------------------------
# BUY / SELL Signal Engine
# ---------------------------------------------------------------------------
class SignalOut(BaseModel):
    signal_id: str
    instrument_id: str
    ticker: str
    forecast_id: str
    run_scope: RunScope
    scenario_id: str | None = None
    state: SignalState
    entry_conditions: str
    eligible_entry_min: float
    eligible_entry_max: float
    profit_target: float
    risk_threshold: float
    thesis_invalidation: str
    forecast_expiry: datetime
    estimated_quantity: int
    estimated_gross_return: float
    estimated_net_return: float
    recheck_reason: str | None = None
    updated_at: datetime


class SignalTransitionRequest(BaseModel):
    target_state: SignalState
    reason: str = Field(..., min_length=3, max_length=500)


# ---------------------------------------------------------------------------
# Scenarios & Market Shock Events
# ---------------------------------------------------------------------------
class ScenarioCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    baseline_forecast_id: str
    included_claim_ids: list[str] = Field(default_factory=list)
    notes: str | None = Field(default=None, max_length=1000)


class MarketShockRequest(BaseModel):
    shock_name: str = Field(..., min_length=2, max_length=120)
    price_shock_pct: float = Field(..., ge=-0.60, le=0.60)
    volatility_multiplier: float = Field(default=1.25, ge=0.5, le=4.0)
    sentiment_delta: float = Field(default=-0.05, ge=-0.5, le=0.5)
    description: str = Field(..., min_length=5, max_length=1000)


class ScenarioWithdrawRequest(BaseModel):
    claim_id: str | None = None
    reason: str = Field(..., min_length=3, max_length=500)


class ScenarioOut(BaseModel):
    scenario_id: str
    user_id: str
    name: str
    status: ScenarioStatus
    baseline_forecast_id: str
    baseline_snapshot_id: str
    included_claim_ids: list[str]
    latest_scenario_forecast_id: str | None = None
    shocks_applied: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Paper Trading & Risk Engine
# ---------------------------------------------------------------------------
class PaperPositionOut(BaseModel):
    instrument_id: str
    ticker: str
    sector: str
    quantity: int
    average_price: float
    market_value: float
    unrealized_pnl: float


class PaperPortfolioOut(BaseModel):
    portfolio_id: str
    user_id: str
    run_scope: RunScope
    scenario_id: str | None = None
    initial_capital: float
    available_cash: float
    total_equity: float
    drawdown_pct: float
    positions: list[PaperPositionOut]
    paper_trading_disclaimer: str = (
        "Educational paper trading only. No real money or live exchange execution."
    )


class PaperTradeRequest(BaseModel):
    portfolio_id: str
    instrument_id: str
    side: TradeSide
    quantity: int = Field(..., gt=0, le=1000000)
    order_type: str = Field(default="MARKET", pattern="^(MARKET|LIMIT)$")
    limit_price: float | None = Field(default=None, gt=0)
    signal_id: str | None = None


class PaperTradeOut(BaseModel):
    trade_id: str
    portfolio_id: str
    instrument_id: str
    ticker: str
    side: TradeSide
    requested_quantity: int
    executed_quantity: int
    execution_status: TradeExecutionStatus
    reference_price: float
    execution_price: float
    estimated_fees_and_taxes: float
    slippage_cost: float
    spread_cost: float
    rejection_reason: str | None = None
    execution_assumptions: dict[str, Any]
    executed_at: datetime


# ---------------------------------------------------------------------------
# Audit History
# ---------------------------------------------------------------------------
class AuditEntryOut(BaseModel):
    audit_id: str
    sequence_no: int
    actor_user_id: str | None
    action: str
    resource_type: str
    resource_id: str
    run_scope: str
    payload_summary: dict[str, Any]
    prev_hash: str
    entry_hash: str
    created_at: datetime


class AuditHistoryResponse(BaseModel):
    chain_valid: bool
    total_entries: int
    entries: list[AuditEntryOut]
