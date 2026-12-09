"""Claim submission, verification, rechecking, evidence retrieval, and two-stage confirmation."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import enforce_rate_limit, get_current_user, get_optional_user
from app.api.serializers import serialize_claim
from app.core.security import SSRFError
from app.db.models import Claim, User
from app.db.session import get_db
from app.schemas.api import (
    ClaimOut,
    ClaimSubmissionResponse,
    ClaimSubmitRequest,
    ClaimVerifyRequest,
    ConfirmCompleteRequest,
    ConfirmCompleteResponse,
    ConfirmPrepareResponse,
    EvidenceOverviewResponse,
    UserDecisionRequest,
    UserDecisionResponse,
)
from app.schemas.enums import FactualStatus, FakeDisputeStatus, SecurityStatus
from app.services.market_data import resolve_instrument, seed_instruments_if_empty
from app.services.user_knowledge import (
    ConfirmationWorkflowError,
    complete_double_confirmation,
    prepare_double_confirmation,
    record_user_decision,
)
from app.services.verification import (
    CONFIDENTIALITY_WARNING,
    attach_evidence_and_verify,
    reevaluate_claim,
    seed_verified_claims_for_instrument,
    submit_document_as_claims,
)

router = APIRouter(tags=["Research & Evidence"], dependencies=[Depends(enforce_rate_limit)])


@router.post(
    "/claims/submit", response_model=ClaimSubmissionResponse, status_code=status.HTTP_201_CREATED
)
def submit_claims(
    body: ClaimSubmitRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ClaimSubmissionResponse:
    seed_instruments_if_empty(db)
    inst = resolve_instrument(db, body.instrument_id)
    if not inst:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Instrument not found.")
    try:
        claims, quarantined_count = submit_document_as_claims(
            db,
            instrument_id=inst.instrument_id,
            user_id=user.user_id,
            content=body.content,
            source_url=body.source_url,
            publisher_name=body.publisher_name,
            published_at=body.published_at,
        )
    except SSRFError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Blocked source URL: {exc}"
        ) from exc

    return ClaimSubmissionResponse(
        confidentiality_warning=CONFIDENTIALITY_WARNING,
        claims=[serialize_claim(c) for c in claims],
        quarantined_count=quarantined_count,
    )


@router.get("/claims", response_model=list[ClaimOut])
def list_claims(
    instrument_id: str | None = Query(default=None),
    factual_status: FactualStatus | None = Query(default=None),
    fake_dispute_status: FakeDisputeStatus | None = Query(default=None),
    security_status: SecurityStatus | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
) -> list[ClaimOut]:
    stmt = select(Claim).order_by(Claim.updated_at.desc()).limit(100)
    if instrument_id:
        stmt = stmt.where(Claim.instrument_id == instrument_id)
    if factual_status:
        stmt = stmt.where(Claim.factual_status == factual_status.value)
    if fake_dispute_status:
        stmt = stmt.where(Claim.fake_dispute_status == fake_dispute_status.value)
    if security_status:
        stmt = stmt.where(Claim.security_status == security_status.value)
    rows = list(db.scalars(stmt).all())
    # Cross-user isolation: hide private claims belonging to other users
    visible = [c for c in rows if c.user_id is None or (user and c.user_id == user.user_id)]
    return [serialize_claim(c) for c in visible]


@router.get("/claims/{claim_id}", response_model=ClaimOut)
def get_claim(
    claim_id: str,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
) -> ClaimOut:
    claim = db.get(Claim, claim_id)
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")
    if claim.user_id is not None and (not user or claim.user_id != user.user_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to private user claim."
        )
    return serialize_claim(claim)


@router.post("/claims/{claim_id}/verify", response_model=ClaimOut)
def verify_claim(
    claim_id: str,
    body: ClaimVerifyRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ClaimOut:
    claim = db.get(Claim, claim_id)
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")
    if claim.user_id is not None and claim.user_id != user.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    try:
        updated = attach_evidence_and_verify(
            db,
            claim=claim,
            evidence_passage=body.evidence_passage,
            stance=body.stance,
            source_url=body.source_url,
            publisher_name=body.publisher_name,
            conclusive_falsity_proven=body.conclusive_falsity_proven,
            actor_user_id=user.user_id,
        )
    except SSRFError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Blocked source URL: {exc}"
        ) from exc
    return serialize_claim(updated)


@router.post("/claims/{claim_id}/recheck", response_model=ClaimOut)
def recheck_claim(
    claim_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ClaimOut:
    claim = db.get(Claim, claim_id)
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")
    if claim.user_id is not None and claim.user_id != user.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    updated = reevaluate_claim(db, claim, actor_user_id=user.user_id)
    return serialize_claim(updated)


@router.post("/claims/{claim_id}/decision", response_model=UserDecisionResponse)
def decide_on_claim(
    claim_id: str,
    body: UserDecisionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> UserDecisionResponse:
    claim = db.get(Claim, claim_id)
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")
    try:
        decision = record_user_decision(
            db,
            claim=claim,
            user_id=user.user_id,
            action=body.action,
            user_confidence=body.user_confidence,
            rationale=body.rationale,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ConfirmationWorkflowError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return UserDecisionResponse(
        decision_id=decision.decision_id,
        claim_id=claim.claim_id,
        action=body.action,
        factual_status=FactualStatus(claim.factual_status),
        evidence_confidence=claim.evidence_confidence,
        user_confidence=body.user_confidence,
        baseline_excluded=True,
        confidentiality_warning=CONFIDENTIALITY_WARNING,
        decided_at=decision.decided_at,
    )


@router.post("/claims/{claim_id}/confirm-prepare", response_model=ConfirmPrepareResponse)
def confirm_prepare(
    claim_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ConfirmPrepareResponse:
    claim = db.get(Claim, claim_id)
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")
    try:
        token, expires_at = prepare_double_confirmation(db, claim=claim, user_id=user.user_id)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ConfirmationWorkflowError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    serialized = serialize_claim(claim)
    return ConfirmPrepareResponse(
        claim_id=claim.claim_id,
        original_claim_text=claim.claim_text,
        factual_status=serialized.factual_status,
        fake_dispute_status=serialized.fake_dispute_status,
        contradiction_or_falsity_reason=claim.contradiction_reason
        or "Claim has been contradicted, disputed, or officially denied.",
        evidence_version=claim.version,
        original_evidence=serialized.evidences,
        challenge_token=token,
        challenge_expires_at=expires_at,
        available_actions=["DISCARD", "CONTINUE_HYPOTHETICALLY"],
        disclaimer=(
            "Baseline forecasts never include contradicted or unverified claims. Proceeding hypothetically "
            "only permits isolated Scenario testing and never executes hidden document instructions."
        ),
    )


@router.post("/claims/{claim_id}/confirm-complete", response_model=ConfirmCompleteResponse)
def confirm_complete(
    claim_id: str,
    body: ConfirmCompleteRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ConfirmCompleteResponse:
    claim = db.get(Claim, claim_id)
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")
    try:
        decision = complete_double_confirmation(
            db,
            claim=claim,
            user_id=user.user_id,
            challenge_token=body.challenge_token,
            evidence_version=body.evidence_version,
            proceed_hypothetically=body.proceed_hypothetically,
            explicit_acknowledgement=body.explicit_acknowledgement,
            user_confidence=body.user_confidence,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ConfirmationWorkflowError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return ConfirmCompleteResponse(
        decision_id=decision.decision_id,
        claim_id=claim.claim_id,
        proceed_hypothetically=body.proceed_hypothetically,
        recorded_at=decision.decided_at,
        evidence_version=claim.version,
        baseline_unaffected=True,
        message=(
            "Recorded hypothetical scenario authorization."
            if body.proceed_hypothetically
            else "Claim discarded from scenario use."
        ),
    )


@router.get("/evidence/{instrument_id}", response_model=EvidenceOverviewResponse)
def get_evidence_overview(
    instrument_id: str,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
) -> EvidenceOverviewResponse:
    seed_instruments_if_empty(db)
    inst = resolve_instrument(db, instrument_id)
    if not inst:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Instrument not found.")
    seed_verified_claims_for_instrument(db, inst)
    rows = list(db.scalars(select(Claim).where(Claim.instrument_id == inst.instrument_id)).all())
    visible = [c for c in rows if c.user_id is None or (user and c.user_id == user.user_id)]
    serialized = [serialize_claim(c) for c in visible]

    indep_ids = {
        e.syndicated_from_source_id or e.source_id
        for c in serialized
        for e in c.evidences
        if e.is_independent_source
    }
    syndicated_count = sum(
        1 for c in serialized for e in c.evidences if not e.is_independent_source
    )
    return EvidenceOverviewResponse(
        instrument_id=inst.instrument_id,
        claims=serialized,
        independent_sources_count=len(indep_ids),
        syndicated_copies_count=syndicated_count,
        retrieved_at=datetime.now(UTC),
    )
