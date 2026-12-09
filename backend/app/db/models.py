"""SQLAlchemy ORM models for SignalDesk AI."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


class User(Base):
    __tablename__ = "users"

    user_id: Mapped[str] = mapped_column(
        String(40), primary_key=True, default=lambda: new_id("usr")
    )
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False
    )
    revoked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Instrument(Base):
    __tablename__ = "instruments"

    instrument_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    company_id: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False)
    ticker: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    isin: Mapped[str] = mapped_column(String(16), nullable=False, unique=True)
    company_name: Mapped[str] = mapped_column(String(200), nullable=False)
    sector: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), default="ACTIVE", nullable=False)
    previous_tickers: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    delisted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lot_size: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    circuit_limit_pct: Mapped[float] = mapped_column(Float, default=0.20, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    __table_args__ = (UniqueConstraint("exchange", "ticker", name="uq_instrument_exchange_ticker"),)


class MarketSnapshot(Base):
    __tablename__ = "market_snapshots"

    snapshot_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("snp")
    )
    instrument_id: Mapped[str] = mapped_column(
        ForeignKey("instruments.instrument_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    company_id: Mapped[str] = mapped_column(String(40), nullable=False)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False)
    ticker: Mapped[str] = mapped_column(String(32), nullable=False)
    isin: Mapped[str] = mapped_column(String(16), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    source_url: Mapped[str] = mapped_column(String(512), nullable=False)
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    timestamp_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="INR", nullable=False)
    raw_price: Mapped[float] = mapped_column(Float, nullable=False)
    adjusted_price: Mapped[float] = mapped_column(Float, nullable=False)
    adjustment_basis: Mapped[str] = mapped_column(String(64), nullable=False)
    volume: Mapped[int] = mapped_column(Integer, nullable=False)
    corporate_action_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_version: Mapped[str] = mapped_column(String(64), nullable=False)
    is_cached_fallback: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    market_session_status: Mapped[str] = mapped_column(String(32), nullable=False)
    is_halted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    circuit_limit_hit: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    avg_daily_volume_20d: Mapped[int] = mapped_column(Integer, default=100000, nullable=False)
    volatility_annualized: Mapped[float] = mapped_column(Float, default=0.22, nullable=False)
    dividend_yield: Mapped[float] = mapped_column(Float, default=0.01, nullable=False)
    bid_ask_spread_bps: Mapped[float] = mapped_column(Float, default=8.0, nullable=False)
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    is_immutable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    __table_args__ = (
        CheckConstraint("raw_price > 0", name="ck_snapshot_raw_price_pos"),
        CheckConstraint("adjusted_price > 0", name="ck_snapshot_adj_price_pos"),
        CheckConstraint("volume >= 0", name="ck_snapshot_volume_nonneg"),
    )


class SourceDocument(Base):
    __tablename__ = "source_documents"

    source_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("src")
    )
    instrument_id: Mapped[str] = mapped_column(
        ForeignKey("instruments.instrument_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    canonical_url: Mapped[str] = mapped_column(String(2048), nullable=False, index=True)
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    is_permitted_domain: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    publisher_identity: Mapped[str] = mapped_column(String(200), nullable=False)
    document_identifier: Mapped[str] = mapped_column(String(128), nullable=False)
    original_source_id: Mapped[str | None] = mapped_column(
        ForeignKey("source_documents.source_id", ondelete="SET NULL"), nullable=True
    )
    is_independent_origin: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    content_shingle_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    versions: Mapped[list["SourceVersion"]] = relationship(back_populates="source")


class SourceVersion(Base):
    __tablename__ = "source_versions"

    source_version_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("srv")
    )
    source_id: Mapped[str] = mapped_column(
        ForeignKey("source_documents.source_id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    raw_content: Mapped[str] = mapped_column(Text, nullable=False)
    sanitized_content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    security_status: Mapped[str] = mapped_column(String(32), nullable=False)
    security_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_retracted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    correction_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    source: Mapped["SourceDocument"] = relationship(back_populates="versions")


class Claim(Base):
    __tablename__ = "claims"

    claim_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("clm")
    )
    instrument_id: Mapped[str] = mapped_column(
        ForeignKey("instruments.instrument_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True, index=True
    )
    source_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("source_versions.source_version_id", ondelete="SET NULL"), nullable=True
    )
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    sanitized_text: Mapped[str] = mapped_column(Text, nullable=False)
    factual_status: Mapped[str] = mapped_column(
        String(32), default="UNVERIFIED", nullable=False, index=True
    )
    fake_dispute_status: Mapped[str] = mapped_column(String(32), default="NONE", nullable=False)
    security_status: Mapped[str] = mapped_column(String(32), default="CLEAN", nullable=False)
    evidence_confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    user_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    contradiction_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    security_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    event_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    evidences: Mapped[list["ClaimEvidence"]] = relationship(back_populates="claim")
    assessments: Mapped[list["VerificationAssessment"]] = relationship(back_populates="claim")

    __table_args__ = (
        CheckConstraint(
            "evidence_confidence >= 0.0 AND evidence_confidence <= 1.0", name="ck_ev_conf_range"
        ),
    )


class ClaimEvidence(Base):
    __tablename__ = "claim_evidences"

    evidence_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("evd")
    )
    claim_id: Mapped[str] = mapped_column(
        ForeignKey("claims.claim_id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_id: Mapped[str] = mapped_column(
        ForeignKey("source_documents.source_id", ondelete="RESTRICT"), nullable=False
    )
    source_version_id: Mapped[str] = mapped_column(
        ForeignKey("source_versions.source_version_id", ondelete="RESTRICT"), nullable=False
    )
    stance: Mapped[str] = mapped_column(String(32), nullable=False)
    exact_passage: Mapped[str] = mapped_column(Text, nullable=False)
    is_independent_source: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    claim: Mapped["Claim"] = relationship(back_populates="evidences")
    source: Mapped["SourceDocument"] = relationship()


class VerificationAssessment(Base):
    __tablename__ = "verification_assessments"

    assessment_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("vas")
    )
    claim_id: Mapped[str] = mapped_column(
        ForeignKey("claims.claim_id", ondelete="CASCADE"), nullable=False, index=True
    )
    claim_version: Mapped[int] = mapped_column(Integer, nullable=False)
    factual_status: Mapped[str] = mapped_column(String(32), nullable=False)
    fake_dispute_status: Mapped[str] = mapped_column(String(32), nullable=False)
    security_status: Mapped[str] = mapped_column(String(32), nullable=False)
    evidence_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    independent_source_count: Mapped[int] = mapped_column(Integer, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    assessed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    claim: Mapped["Claim"] = relationship(back_populates="assessments")


class ConfirmationChallenge(Base):
    __tablename__ = "confirmation_challenges"

    challenge_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("chg")
    )
    claim_id: Mapped[str] = mapped_column(
        ForeignKey("claims.claim_id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    evidence_version: Mapped[int] = mapped_column(Integer, nullable=False)
    stage_one_verified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class UserDecision(Base):
    __tablename__ = "user_decisions"

    decision_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("dec")
    )
    claim_id: Mapped[str] = mapped_column(
        ForeignKey("claims.claim_id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    user_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    evidence_version: Mapped[int] = mapped_column(Integer, nullable=False)
    challenge_id: Mapped[str | None] = mapped_column(
        ForeignKey("confirmation_challenges.challenge_id", ondelete="SET NULL"), nullable=True
    )
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class AnalysisJob(Base):
    __tablename__ = "analysis_jobs"

    job_id: Mapped[str] = mapped_column(String(48), primary_key=True, default=lambda: new_id("job"))
    job_type: Mapped[str] = mapped_column(String(40), nullable=False)
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False, index=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class ForecastRun(Base):
    __tablename__ = "forecast_runs"

    forecast_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("fct")
    )
    run_scope: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    baseline_forecast_id: Mapped[str | None] = mapped_column(
        ForeignKey("forecast_runs.forecast_id", ondelete="RESTRICT"), nullable=True
    )
    scenario_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True
    )
    instrument_id: Mapped[str] = mapped_column(
        ForeignKey("instruments.instrument_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    ticker: Mapped[str] = mapped_column(String(32), nullable=False)
    starting_price: Mapped[float] = mapped_column(Float, nullable=False)
    price_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    return_definition: Mapped[str] = mapped_column(String(24), nullable=False)
    forecast_horizon: Mapped[str] = mapped_column(String(16), nullable=False)
    benchmark: Mapped[str] = mapped_column(String(64), default="NIFTY 50", nullable=False)
    expected_return: Mapped[float] = mapped_column(Float, nullable=False)
    lower_estimate: Mapped[float] = mapped_column(Float, nullable=False)
    central_estimate: Mapped[float] = mapped_column(Float, nullable=False)
    upper_estimate: Mapped[float] = mapped_column(Float, nullable=False)
    downside_estimate: Mapped[float] = mapped_column(Float, nullable=False)
    forecast_uncertainty: Mapped[float] = mapped_column(Float, nullable=False)
    probability_positive: Mapped[float] = mapped_column(Float, nullable=False)
    transaction_cost_assumptions: Mapped[dict] = mapped_column(JSON, nullable=False)
    evidence_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    market_snapshot_id: Mapped[str] = mapped_column(
        ForeignKey("market_snapshots.snapshot_id", ondelete="RESTRICT"), nullable=False
    )
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    formula_version: Mapped[str] = mapped_column(String(64), nullable=False)
    calibration_notice: Mapped[str] = mapped_column(Text, nullable=False)
    simple_explanation: Mapped[str] = mapped_column(Text, nullable=False)
    projected_series: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    __table_args__ = (
        CheckConstraint("starting_price > 0", name="ck_forecast_start_price_pos"),
        CheckConstraint(
            "probability_positive >= 0.0 AND probability_positive <= 1.0", name="ck_forecast_prob"
        ),
        CheckConstraint("run_scope IN ('BASELINE', 'SCENARIO')", name="ck_forecast_scope"),
    )


class AgentMessage(Base):
    __tablename__ = "agent_messages"

    message_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("msg")
    )
    forecast_id: Mapped[str] = mapped_column(
        ForeignKey("forecast_runs.forecast_id", ondelete="CASCADE"), nullable=False, index=True
    )
    run_scope: Mapped[str] = mapped_column(String(16), nullable=False)
    agent_identity: Mapped[str] = mapped_column(String(64), nullable=False)
    authorized_role: Mapped[str] = mapped_column(String(16), nullable=False)
    schema_version: Mapped[str] = mapped_column(String(24), default="1.0", nullable=False)
    evidence_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    payload_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    timestamp_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class ScanRun(Base):
    __tablename__ = "scan_runs"

    scan_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("scn")
    )
    job_id: Mapped[str] = mapped_column(
        ForeignKey("analysis_jobs.job_id", ondelete="RESTRICT"), nullable=False
    )
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True
    )
    forecast_horizon: Mapped[str] = mapped_column(String(16), nullable=False)
    outcome_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    winner_instrument_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    risk_adjusted_instrument_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    total_eligible: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    scanned_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    analyzed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    excluded_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    exclusion_reasons: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    data_timestamps: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    ranking_criteria: Mapped[str] = mapped_column(Text, nullable=False)
    risk_summary: Mapped[str] = mapped_column(Text, nullable=False)
    candidates_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SignalRecord(Base):
    __tablename__ = "signal_records"

    signal_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("sig")
    )
    instrument_id: Mapped[str] = mapped_column(
        ForeignKey("instruments.instrument_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    ticker: Mapped[str] = mapped_column(String(32), nullable=False)
    forecast_id: Mapped[str] = mapped_column(
        ForeignKey("forecast_runs.forecast_id", ondelete="RESTRICT"), nullable=False
    )
    run_scope: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    scenario_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True
    )
    state: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    entry_conditions: Mapped[str] = mapped_column(Text, nullable=False)
    eligible_entry_min: Mapped[float] = mapped_column(Float, nullable=False)
    eligible_entry_max: Mapped[float] = mapped_column(Float, nullable=False)
    profit_target: Mapped[float] = mapped_column(Float, nullable=False)
    risk_threshold: Mapped[float] = mapped_column(Float, nullable=False)
    thesis_invalidation: Mapped[str] = mapped_column(Text, nullable=False)
    forecast_expiry: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    estimated_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_gross_return: Mapped[float] = mapped_column(Float, nullable=False)
    estimated_net_return: Mapped[float] = mapped_column(Float, nullable=False)
    recheck_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class SignalTransition(Base):
    __tablename__ = "signal_transitions"

    transition_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("str")
    )
    signal_id: Mapped[str] = mapped_column(
        ForeignKey("signal_records.signal_id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_state: Mapped[str] = mapped_column(String(32), nullable=False)
    to_state: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    transitioned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class ScenarioRun(Base):
    __tablename__ = "scenario_runs"

    scenario_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("sce")
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="ACTIVE", nullable=False)
    baseline_forecast_id: Mapped[str] = mapped_column(
        ForeignKey("forecast_runs.forecast_id", ondelete="RESTRICT"), nullable=False
    )
    baseline_snapshot_id: Mapped[str] = mapped_column(
        ForeignKey("market_snapshots.snapshot_id", ondelete="RESTRICT"), nullable=False
    )
    included_claim_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    latest_scenario_forecast_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    shocks_applied: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class MarketShockEvent(Base):
    __tablename__ = "market_shock_events"

    shock_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("shk")
    )
    scenario_id: Mapped[str] = mapped_column(
        ForeignKey("scenario_runs.scenario_id", ondelete="CASCADE"), nullable=False, index=True
    )
    shock_name: Mapped[str] = mapped_column(String(120), nullable=False)
    price_shock_pct: Mapped[float] = mapped_column(Float, nullable=False)
    volatility_multiplier: Mapped[float] = mapped_column(Float, nullable=False)
    sentiment_delta: Mapped[float] = mapped_column(Float, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class PaperPortfolio(Base):
    __tablename__ = "paper_portfolios"

    portfolio_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("prt")
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    run_scope: Mapped[str] = mapped_column(String(16), nullable=False)
    scenario_id: Mapped[str | None] = mapped_column(
        ForeignKey("scenario_runs.scenario_id", ondelete="CASCADE"), nullable=True
    )
    initial_capital: Mapped[float] = mapped_column(Float, default=1_000_000.0, nullable=False)
    available_cash: Mapped[float] = mapped_column(Float, default=1_000_000.0, nullable=False)
    peak_equity: Mapped[float] = mapped_column(Float, default=1_000_000.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    positions: Mapped[list["PaperPosition"]] = relationship(back_populates="portfolio")

    __table_args__ = (
        CheckConstraint("available_cash >= 0", name="ck_portfolio_cash_nonneg"),
        CheckConstraint("run_scope IN ('BASELINE', 'SCENARIO')", name="ck_portfolio_scope"),
    )


class PaperPosition(Base):
    __tablename__ = "paper_positions"

    position_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("pos")
    )
    portfolio_id: Mapped[str] = mapped_column(
        ForeignKey("paper_portfolios.portfolio_id", ondelete="CASCADE"), nullable=False, index=True
    )
    instrument_id: Mapped[str] = mapped_column(
        ForeignKey("instruments.instrument_id", ondelete="RESTRICT"), nullable=False
    )
    ticker: Mapped[str] = mapped_column(String(32), nullable=False)
    sector: Mapped[str] = mapped_column(String(80), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    average_price: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    portfolio: Mapped["PaperPortfolio"] = relationship(back_populates="positions")

    __table_args__ = (
        UniqueConstraint("portfolio_id", "instrument_id", name="uq_portfolio_instrument"),
        CheckConstraint("quantity >= 0", name="ck_position_qty_nonneg"),
    )


class PaperTrade(Base):
    __tablename__ = "paper_trades"

    trade_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("trd")
    )
    portfolio_id: Mapped[str] = mapped_column(
        ForeignKey("paper_portfolios.portfolio_id", ondelete="CASCADE"), nullable=False, index=True
    )
    instrument_id: Mapped[str] = mapped_column(
        ForeignKey("instruments.instrument_id", ondelete="RESTRICT"), nullable=False
    )
    ticker: Mapped[str] = mapped_column(String(32), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    requested_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    executed_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    execution_status: Mapped[str] = mapped_column(String(24), nullable=False)
    reference_price: Mapped[float] = mapped_column(Float, nullable=False)
    execution_price: Mapped[float] = mapped_column(Float, nullable=False)
    estimated_fees_and_taxes: Mapped[float] = mapped_column(Float, nullable=False)
    slippage_cost: Mapped[float] = mapped_column(Float, nullable=False)
    spread_cost: Mapped[float] = mapped_column(Float, nullable=False)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    execution_assumptions: Mapped[dict] = mapped_column(JSON, nullable=False)
    snapshot_id: Mapped[str] = mapped_column(String(48), nullable=False)
    executed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class ForecastOutcome(Base):
    __tablename__ = "forecast_outcomes"

    outcome_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("out")
    )
    forecast_id: Mapped[str] = mapped_column(
        ForeignKey("forecast_runs.forecast_id", ondelete="CASCADE"), unique=True, nullable=False
    )
    realized_price: Mapped[float] = mapped_column(Float, nullable=False)
    realized_return: Mapped[float] = mapped_column(Float, nullable=False)
    benchmark_return: Mapped[float] = mapped_column(Float, nullable=False)
    within_interval: Mapped[bool] = mapped_column(Boolean, nullable=False)
    direction_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    abs_error: Mapped[float] = mapped_column(Float, nullable=False)
    realized_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class ModelReliabilitySnapshot(Base):
    __tablename__ = "model_reliability_snapshots"

    reliability_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("rel")
    )
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    formula_version: Mapped[str] = mapped_column(String(64), nullable=False)
    evaluated_forecasts: Mapped[int] = mapped_column(Integer, nullable=False)
    directional_accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    mean_absolute_error: Mapped[float | None] = mapped_column(Float, nullable=True)
    interval_coverage_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    benchmark_excess_return: Mapped[float | None] = mapped_column(Float, nullable=True)
    drift_score: Mapped[float] = mapped_column(Float, nullable=False)
    is_calibrated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    signals_suspended: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    suspension_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    audit_id: Mapped[str] = mapped_column(
        String(48), primary_key=True, default=lambda: new_id("aud")
    )
    sequence_no: Mapped[int] = mapped_column(Integer, unique=True, nullable=False, index=True)
    actor_user_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(48), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(64), nullable=False)
    run_scope: Mapped[str] = mapped_column(String(16), default="BASELINE", nullable=False)
    payload_summary: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    entry_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"

    id: Mapped[str] = mapped_column(String(48), primary_key=True, default=lambda: new_id("idp"))
    user_id: Mapped[str] = mapped_column(String(40), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(120), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint("user_id", "endpoint", "idempotency_key", name="uq_idempotency_scope"),
        Index("ix_idempotency_lookup", "user_id", "endpoint", "idempotency_key"),
    )
