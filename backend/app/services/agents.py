"""Bounded four-agent research orchestration (Bull, Bear, Judge, Risk)."""

import uuid
from datetime import UTC, datetime

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AgentMessage, Claim, Instrument, MarketSnapshot
from app.schemas.enums import AgentRole, FactualStatus, FakeDisputeStatus, RunScope, SecurityStatus


class AgentMessageSchema(BaseModel):
    """Strict inter-agent message schema validated before persistence."""

    message_id: str
    agent_identity: str
    authorized_role: AgentRole
    timestamp_utc: datetime
    schema_version: str = "1.0"
    evidence_ids: list[str]
    summary: str = Field(..., min_length=10, max_length=2000)
    key_points: list[str] = Field(..., min_length=1, max_length=10)
    risk_flags: list[str] = Field(default_factory=list)
    evidence_quality_score: float = Field(..., ge=0.0, le=1.0)
    directional_tilt: float = Field(..., ge=-1.0, le=1.0)


def filter_claims_for_scope(
    db: Session,
    *,
    instrument_id: str,
    run_scope: RunScope,
    included_claim_ids: list[str] | None = None,
) -> list[Claim]:
    """Enforce strict baseline vs scenario claim isolation.

    BASELINE accepts ONLY independently VERIFIED, CLEAN, non-disputed claims.
    SCENARIO starts from verified baseline claims plus explicitly selected user/hypothetical claims.
    """
    all_claims = list(db.scalars(select(Claim).where(Claim.instrument_id == instrument_id)).all())
    safe_claims: list[Claim] = []
    included_set = set(included_claim_ids or [])

    for claim in all_claims:
        if claim.security_status in {
            SecurityStatus.BLOCKED.value,
            SecurityStatus.QUARANTINED.value,
        }:
            continue
        is_verified_baseline = (
            claim.factual_status == FactualStatus.VERIFIED.value
            and claim.fake_dispute_status == FakeDisputeStatus.NONE.value
            and claim.security_status == SecurityStatus.CLEAN.value
        )
        if run_scope == RunScope.BASELINE:
            if is_verified_baseline and claim.user_id is None:
                safe_claims.append(claim)
            elif is_verified_baseline and claim.evidence_confidence >= 0.60:
                safe_claims.append(claim)
        else:
            if is_verified_baseline or claim.claim_id in included_set:
                safe_claims.append(claim)
    return safe_claims


def _classify_claim_sentiment(text: str) -> float:
    """Deterministic lexical sentiment signal over sanitized factual text (-1.0 to +1.0)."""
    lowered = text.lower()
    pos_terms = (
        "grew",
        "expansion",
        "raised",
        "steady",
        "resilient",
        "improvement",
        "strong",
        "gain",
        "stable",
        "wins",
        "upward",
    )
    neg_terms = (
        "caution",
        "pressure",
        "weighed",
        "moderation",
        "risk",
        "inspection",
        "remediation",
        "decline",
        "loss",
        "cut",
        "lawsuit",
        "default",
        "halt",
    )
    pos_hits = sum(1 for t in pos_terms if t in lowered)
    neg_hits = sum(1 for t in neg_terms if t in lowered)
    if pos_hits == 0 and neg_hits == 0:
        return 0.05
    return max(-1.0, min(1.0, (pos_hits - neg_hits) / max(1, pos_hits + neg_hits)))


def run_multi_agent_research(
    db: Session,
    *,
    instrument: Instrument,
    snapshot: MarketSnapshot,
    claims: list[Claim],
    run_scope: RunScope,
) -> tuple[list[AgentMessageSchema], dict[str, float]]:
    """Execute bounded Bull, Bear, Judge, and Risk agents with strict schema validation.

    Returns validated agent messages and deterministic quantitative signals for the forecast engine.
    """
    if not claims:
        raise ValueError(
            f"No eligible claims available for {instrument.instrument_id} in {run_scope.value} scope."
        )

    now = datetime.now(UTC)
    positive_claims: list[Claim] = []
    negative_claims: list[Claim] = []

    for c in claims:
        tilt = _classify_claim_sentiment(c.sanitized_text)
        if tilt >= 0:
            positive_claims.append(c)
        else:
            negative_claims.append(c)

    # Ensure each agent receives only sanitized text and authorized claim IDs
    bull_ids = [c.claim_id for c in (positive_claims or claims)]
    bear_ids = [c.claim_id for c in (negative_claims or claims)]
    all_ids = [c.claim_id for c in claims]

    avg_ev_conf = sum(c.evidence_confidence for c in claims) / len(claims)
    bull_strength = sum(
        max(0.1, _classify_claim_sentiment(c.sanitized_text)) * max(0.3, c.evidence_confidence)
        for c in positive_claims
    ) / max(1, len(claims))
    bear_strength = sum(
        max(0.1, abs(_classify_claim_sentiment(c.sanitized_text))) * max(0.3, c.evidence_confidence)
        for c in negative_claims
    ) / max(1, len(claims))

    # 1. BULL AGENT
    bull_points = [
        f"[{c.claim_id}] {c.sanitized_text} (evidence_conf={c.evidence_confidence:.2f})"
        for c in (positive_claims[:3] or claims[:2])
    ]
    bull_msg = AgentMessageSchema(
        message_id=f"msg_{uuid.uuid4().hex[:14]}",
        agent_identity="signaldesk-bull-agent-v1",
        authorized_role=AgentRole.BULL,
        timestamp_utc=now,
        evidence_ids=bull_ids,
        summary=(
            f"Bull case for {instrument.ticker}: {len(positive_claims)} supportive verified claim(s) "
            f"highlight operational momentum and liquidity ({snapshot.avg_daily_volume_20d:,} 20d avg volume)."
        ),
        key_points=bull_points,
        risk_flags=[]
        if positive_claims
        else ["No strictly positive claim found; citing neutral baseline."],
        evidence_quality_score=round(avg_ev_conf, 3),
        directional_tilt=round(min(0.85, bull_strength), 3),
    )

    # 2. BEAR AGENT (always preserves genuine negative news & adverse risks)
    bear_points = [
        f"[{c.claim_id}] {c.sanitized_text} (evidence_conf={c.evidence_confidence:.2f})"
        for c in negative_claims[:3]
    ]
    if not bear_points:
        bear_points = [
            f"Annualized volatility of {snapshot.volatility_annualized:.1%} creates meaningful drawdown risk.",
            "Macro and sector cyclicality could compress valuation multiples over the forecast horizon.",
        ]
    bear_msg = AgentMessageSchema(
        message_id=f"msg_{uuid.uuid4().hex[:14]}",
        agent_identity="signaldesk-bear-agent-v1",
        authorized_role=AgentRole.BEAR,
        timestamp_utc=now,
        evidence_ids=bear_ids,
        summary=(
            f"Bear case for {instrument.ticker}: {len(negative_claims)} adverse/cautionary claim(s) "
            f"and {snapshot.volatility_annualized:.1%} annualized volatility warrant downside caution."
        ),
        key_points=bear_points,
        risk_flags=[
            f"Volatility={snapshot.volatility_annualized:.1%}",
            f"AdverseClaims={len(negative_claims)}",
        ],
        evidence_quality_score=round(avg_ev_conf, 3),
        directional_tilt=round(-min(0.85, max(0.15, bear_strength)), 3),
    )

    # 3. RISK AGENT
    risk_flags: list[str] = []
    if snapshot.is_cached_fallback:
        risk_flags.append("Using labelled cached snapshot fallback (live feed unavailable).")
    if snapshot.volatility_annualized > 0.30:
        risk_flags.append("Elevated annualized volatility above 30% threshold.")
    if snapshot.avg_daily_volume_20d < 1_000_000:
        risk_flags.append("Moderate daily liquidity; enforce tighter participation limits.")
    if snapshot.circuit_limit_hit or snapshot.is_halted:
        risk_flags.append("Trading halt or circuit limit active.")

    liquidity_score = min(1.0, snapshot.avg_daily_volume_20d / 5_000_000)
    risk_msg = AgentMessageSchema(
        message_id=f"msg_{uuid.uuid4().hex[:14]}",
        agent_identity="signaldesk-risk-agent-v1",
        authorized_role=AgentRole.RISK,
        timestamp_utc=now,
        evidence_ids=all_ids,
        summary=(
            f"Risk assessment for {instrument.ticker} ({instrument.sector}): "
            f"annualized vol {snapshot.volatility_annualized:.1%}, spread {snapshot.bid_ask_spread_bps:.1f} bps, "
            f"liquidity score {liquidity_score:.2f}/1.00."
        ),
        key_points=[
            f"Sector concentration group: {instrument.sector}",
            f"20-day average volume: {snapshot.avg_daily_volume_20d:,} shares",
            f"Estimated bid-ask spread: {snapshot.bid_ask_spread_bps:.1f} bps",
        ],
        risk_flags=risk_flags,
        evidence_quality_score=round(avg_ev_conf, 3),
        directional_tilt=round(-0.15 * snapshot.volatility_annualized, 3),
    )

    # 4. JUDGE AGENT (weighs evidence quality & opposing evidence, never majority voting alone)
    unverified_count = sum(1 for c in claims if c.factual_status != FactualStatus.VERIFIED.value)
    evidence_weighted_tilt = (bull_msg.directional_tilt + bear_msg.directional_tilt) * avg_ev_conf
    judge_summary = (
        f"Judge synthesis for {instrument.ticker}: weighed {len(claims)} claim(s) "
        f"(avg evidence confidence {avg_ev_conf:.2f}, unverified/scenario={unverified_count}). "
        f"Bull thesis balanced against Bear risks and {snapshot.volatility_annualized:.1%} volatility."
    )
    judge_msg = AgentMessageSchema(
        message_id=f"msg_{uuid.uuid4().hex[:14]}",
        agent_identity="signaldesk-judge-agent-v1",
        authorized_role=AgentRole.JUDGE,
        timestamp_utc=now,
        evidence_ids=all_ids,
        summary=judge_summary,
        key_points=[
            f"Evidence quality score: {avg_ev_conf:.2f} across {len(claims)} traceable claims",
            f"Opposing risks preserved: {len(bear_msg.key_points)} bear factor(s) factored into downside.",
            f"Net evidence-weighted directional tilt: {evidence_weighted_tilt:+.3f} (passed to deterministic math).",
        ],
        risk_flags=risk_flags,
        evidence_quality_score=round(avg_ev_conf, 3),
        directional_tilt=round(max(-0.8, min(0.8, evidence_weighted_tilt)), 3),
    )

    messages = [bull_msg, bear_msg, risk_msg, judge_msg]
    # Validate all messages strictly via Pydantic roundtrip
    for msg in messages:
        try:
            AgentMessageSchema.model_validate(msg.model_dump())
        except ValidationError as exc:
            raise ValueError(
                f"Agent schema validation failed for {msg.authorized_role}: {exc}"
            ) from exc

    metrics = {
        "evidence_quality_score": avg_ev_conf,
        "evidence_weighted_tilt": judge_msg.directional_tilt,
        "unverified_fraction": unverified_count / max(1, len(claims)),
    }
    return messages, metrics


def persist_agent_messages(
    db: Session,
    *,
    forecast_id: str,
    run_scope: RunScope,
    messages: list[AgentMessageSchema],
) -> None:
    """Persist validated inter-agent debate messages linked to a forecast run."""
    for msg in messages:
        db.add(
            AgentMessage(
                message_id=msg.message_id,
                forecast_id=forecast_id,
                run_scope=run_scope.value,
                agent_identity=msg.agent_identity,
                authorized_role=msg.authorized_role.value,
                schema_version=msg.schema_version,
                evidence_ids=msg.evidence_ids,
                payload_json=msg.model_dump(mode="json"),
                timestamp_utc=msg.timestamp_utc,
            )
        )
    db.flush()
