"""One-click baseline stock scanner endpoints."""

from threading import BoundedSemaphore

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    check_idempotency,
    enforce_rate_limit,
    get_idempotency_key,
    get_optional_user,
    store_idempotency,
)
from app.api.serializers import serialize_scan
from app.core.config import get_settings
from app.db.models import ScanRun, User
from app.db.session import get_db
from app.schemas.api import ScanCoverageOut, ScanResultOut, ScanStartRequest
from app.services.scanner import execute_baseline_scan

router = APIRouter(
    prefix="/scans", tags=["Stock Scanner"], dependencies=[Depends(enforce_rate_limit)]
)
_scan_semaphore = BoundedSemaphore(value=get_settings().max_concurrent_jobs)


@router.post("", response_model=ScanResultOut, status_code=status.HTTP_201_CREATED)
def start_scan(
    body: ScanStartRequest,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> ScanResultOut | dict:
    uid = user.user_id if user else "anonymous"
    cached = check_idempotency(
        db,
        user_id=uid,
        endpoint="POST:/api/v1/scans",
        idempotency_key=idempotency_key,
        payload=body.model_dump(),
    )
    if cached is not None:
        return ScanResultOut.model_validate(cached)

    if not _scan_semaphore.acquire(blocking=False):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Maximum concurrent scan jobs reached; please try again shortly.",
        )
    try:
        scan, _ = execute_baseline_scan(
            db,
            user_id=user.user_id if user else None,
            forecast_horizon=body.forecast_horizon,
            universe_filter=body.universe_filter,
            idempotency_key=idempotency_key,
        )
        result = serialize_scan(db, scan)
        store_idempotency(
            db,
            user_id=uid,
            endpoint="POST:/api/v1/scans",
            idempotency_key=idempotency_key,
            payload=body.model_dump(),
            response_status=status.HTTP_201_CREATED,
            response_body=result.model_dump(mode="json"),
        )
        return result
    finally:
        _scan_semaphore.release()


@router.get("", response_model=list[ScanResultOut])
def list_scans(db: Session = Depends(get_db)) -> list[ScanResultOut]:
    rows = db.scalars(select(ScanRun).order_by(ScanRun.started_at.desc()).limit(20)).all()
    return [serialize_scan(db, r) for r in rows]


@router.get("/{scan_id}", response_model=ScanResultOut)
def get_scan(scan_id: str, db: Session = Depends(get_db)) -> ScanResultOut:
    scan = db.get(ScanRun, scan_id)
    if not scan:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan run not found.")
    return serialize_scan(db, scan)


@router.get("/{scan_id}/coverage", response_model=ScanCoverageOut)
def get_scan_coverage(scan_id: str, db: Session = Depends(get_db)) -> ScanCoverageOut:
    scan = db.get(ScanRun, scan_id)
    if not scan:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan run not found.")
    return serialize_scan(db, scan).coverage
