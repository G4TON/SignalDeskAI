"""User Knowledge Engine and Two-Stage Confirmed-Fake Confirmation Workflow."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Claim, ConfirmationChallenge, UserDecision
from app.schemas.enums import FactualStatus, FakeDisputeStatus, UserDecisionAction
from app.services.audit import record_audit_event
from app.services.verification import CONFIDENTIALITY_WARNING


class ConfirmationWorkflowError(ValueError):
    """Raised when confirmation preparation or completion violates security rules."""


def _validate_claim_access(claim: Claim, user_id: str) -> None:
    """Enforce cross-user isolation on private user-submitted claims."""
    if claim.user_id is not None and claim.user_id != user_id:
        raise PermissionError("Access denied: claim belongs to another user")


def record_user_decision(
    db: Session,
    *,
    claim: Claim,
    user_id: str,
    action: UserDecisionAction,
    user_confidence: float,
    rationale: str | None = None,
) -> UserDecision:
    """Record user's assumption/ignore/recheck decision without altering independent evidence."""
    _validate_claim_access(claim, user_id)

    if claim.fake_dispute_status == FakeDisputeStatus.CONFIRMED_FALSE.value and action in {
        UserDecisionAction.CONFIRM_ASSUMPTION,
        UserDecisionAction.USE_HYPOTHETICALLY,
    }:
        raise ConfirmationWorkflowError(
            "Confirmed-false claims require the two-stage confirmation workflow (/confirm-prepare -> /confirm-complete)."
        )

    # Keep user_confidence separate from evidence_confidence.
    # Never overwrite independent VERIFIED/CONTRADICTED assessments!
    claim.user_confidence = user_confidence
    if (
        action == UserDecisionAction.CONFIRM_ASSUMPTION
        and claim.factual_status == FactualStatus.UNVERIFIED.value
    ):
        claim.factual_status = FactualStatus.USER_CONFIRMED.value
    claim.updated_at = datetime.now(UTC)

    decision = UserDecision(
        claim_id=claim.claim_id,
        user_id=user_id,
        action=action.value,
        user_confidence=user_confidence,
        evidence_version=claim.version,
        rationale=rationale,
    )
    db.add(decision)
    db.flush()

    record_audit_event(
        db,
        action="USER_KNOWLEDGE_DECISION",
        resource_type="claim",
        resource_id=claim.claim_id,
        actor_user_id=user_id,
        run_scope="SCENARIO",
        payload_summary={
            "decision_id": decision.decision_id,
            "action": action.value,
            "user_confidence": user_confidence,
            "evidence_confidence": claim.evidence_confidence,
        },
    )
    return decision


def prepare_double_confirmation(
    db: Session,
    *,
    claim: Claim,
    user_id: str,
    ttl_minutes: int = 10,
) -> tuple[str, datetime]:
    """Stage 1 of two-stage confirmation: issue fresh one-time challenge bound to evidence version."""
    _validate_claim_access(claim, user_id)

    if (
        claim.fake_dispute_status
        not in {
            FakeDisputeStatus.CONFIRMED_FALSE.value,
            FakeDisputeStatus.DISPUTED.value,
            FakeDisputeStatus.OFFICIALLY_DENIED.value,
        }
        and claim.factual_status != FactualStatus.CONTRADICTED.value
    ):
        raise ConfirmationWorkflowError(
            "Two-stage confirmation is reserved for contradicted, disputed, denied, or confirmed-false claims."
        )

    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    expires_at = datetime.now(UTC) + timedelta(minutes=ttl_minutes)

    challenge = ConfirmationChallenge(
        claim_id=claim.claim_id,
        user_id=user_id,
        token_hash=token_hash,
        evidence_version=claim.version,
        stage_one_verified=True,
        expires_at=expires_at,
    )
    db.add(challenge)
    db.flush()

    record_audit_event(
        db,
        action="CONFIRMATION_STAGE1_PREPARED",
        resource_type="claim",
        resource_id=claim.claim_id,
        actor_user_id=user_id,
        run_scope="SCENARIO",
        payload_summary={"challenge_id": challenge.challenge_id, "evidence_version": claim.version},
    )
    return raw_token, expires_at


def complete_double_confirmation(
    db: Session,
    *,
    claim: Claim,
    user_id: str,
    challenge_token: str,
    evidence_version: int,
    proceed_hypothetically: bool,
    explicit_acknowledgement: bool,
    user_confidence: float,
) -> UserDecision:
    """Stage 2 of two-stage confirmation: validate ownership, expiry, version, single-use token."""
    _validate_claim_access(claim, user_id)

    if not explicit_acknowledgement:
        raise ConfirmationWorkflowError("Explicit acknowledgement is required in Stage 2.")

    if evidence_version != claim.version:
        raise ConfirmationWorkflowError(
            f"Evidence version mismatch (submitted {evidence_version}, current {claim.version}). Restart Stage 1."
        )

    token_hash = hashlib.sha256(challenge_token.encode("utf-8")).hexdigest()
    challenge = db.scalar(
        select(ConfirmationChallenge).where(
            ConfirmationChallenge.token_hash == token_hash,
            ConfirmationChallenge.claim_id == claim.claim_id,
            ConfirmationChallenge.user_id == user_id,
        )
    )
    if not challenge:
        raise ConfirmationWorkflowError("Invalid or unauthorized confirmation challenge token.")
    if not challenge.stage_one_verified:
        raise ConfirmationWorkflowError("First-stage confirmation has not been completed.")
    if challenge.consumed_at is not None:
        raise ConfirmationWorkflowError("Confirmation challenge token has already been used.")

    now = datetime.now(UTC)
    expires_utc = challenge.expires_at
    if expires_utc.tzinfo is None:
        expires_utc = expires_utc.replace(tzinfo=UTC)
    if expires_utc <= now:
        raise ConfirmationWorkflowError("Confirmation challenge token has expired.")

    # Consume token atomically inside transaction
    challenge.consumed_at = now
    action = (
        UserDecisionAction.USE_HYPOTHETICALLY
        if proceed_hypothetically
        else UserDecisionAction.IGNORE
    )
    claim.user_confidence = user_confidence if proceed_hypothetically else None
    claim.updated_at = now

    decision = UserDecision(
        claim_id=claim.claim_id,
        user_id=user_id,
        action=action.value,
        user_confidence=user_confidence,
        evidence_version=claim.version,
        challenge_id=challenge.challenge_id,
        rationale=f"Double-confirmed Stage 2 decision ({CONFIDENTIALITY_WARNING})",
        decided_at=now,
    )
    db.add(decision)
    db.flush()

    record_audit_event(
        db,
        action="CONFIRMATION_STAGE2_COMPLETED",
        resource_type="claim",
        resource_id=claim.claim_id,
        actor_user_id=user_id,
        run_scope="SCENARIO",
        payload_summary={
            "decision_id": decision.decision_id,
            "proceed_hypothetically": proceed_hypothetically,
            "evidence_version": claim.version,
        },
    )
    return decision
