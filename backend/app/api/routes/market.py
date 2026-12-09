"""Market data and eligible instrument universe endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import enforce_rate_limit
from app.api.serializers import serialize_market_snapshot
from app.db.models import Instrument
from app.db.session import get_db
from app.schemas.api import InstrumentOut, MarketDataRecordOut
from app.services.market_data import (
    capture_market_snapshot,
    resolve_instrument,
    seed_instruments_if_empty,
)

router = APIRouter(
    prefix="/instruments", tags=["Market Data"], dependencies=[Depends(enforce_rate_limit)]
)


@router.get("", response_model=list[InstrumentOut])
def list_instruments(db: Session = Depends(get_db)) -> list[InstrumentOut]:
    seed_instruments_if_empty(db)
    rows = db.scalars(select(Instrument).order_by(Instrument.ticker.asc())).all()
    return [InstrumentOut.model_validate(r) for r in rows]


@router.get("/{instrument_id}/market-data", response_model=MarketDataRecordOut)
def get_market_data(
    instrument_id: str,
    use_fallback_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> MarketDataRecordOut:
    seed_instruments_if_empty(db)
    inst = resolve_instrument(db, instrument_id)
    if not inst:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Instrument '{instrument_id}' not found by exact ID, ISIN, or ticker.",
        )
    snap = capture_market_snapshot(db, inst, force_snapshot_fallback=use_fallback_only)
    return serialize_market_snapshot(snap)
