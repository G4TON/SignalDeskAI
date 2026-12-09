"""Isolated Scenario and Market Shock endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import enforce_rate_limit, get_current_user
from app.api.serializers import serialize_forecast, serialize_scenario
from app.db.models import ForecastRun, ScenarioRun, User
from app.db.session import get_db
from app.schemas.api import (
    ForecastOut,
    MarketShockRequest,
    ScenarioCreateRequest,
    ScenarioOut,
    ScenarioWithdrawRequest,
)
from app.services.scenario import (
    ScenarioIsolationError,
    apply_market_shock,
    create_isolated_scenario,
    withdraw_scenario_assumption,
)

router = APIRouter(
    prefix="/scenarios", tags=["Scenarios"], dependencies=[Depends(enforce_rate_limit)]
)


@router.post("", response_model=ScenarioOut, status_code=status.HTTP_201_CREATED)
def create_scenario(
    body: ScenarioCreateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ScenarioOut:
    base_fct = db.get(ForecastRun, body.baseline_forecast_id)
    if not base_fct:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Baseline forecast not found."
        )
    try:
        scen = create_isolated_scenario(
            db,
            user_id=user.user_id,
            name=body.name,
            baseline_forecast=base_fct,
            included_claim_ids=body.included_claim_ids,
            notes=body.notes,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ScenarioIsolationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return serialize_scenario(scen)


@router.get("", response_model=list[ScenarioOut])
def list_scenarios(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[ScenarioOut]:
    rows = db.scalars(
        select(ScenarioRun)
        .where(ScenarioRun.user_id == user.user_id)
        .order_by(ScenarioRun.created_at.desc())
    ).all()
    return [serialize_scenario(r) for r in rows]


@router.get("/{scenario_id}", response_model=ScenarioOut)
def get_scenario(
    scenario_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ScenarioOut:
    scen = db.get(ScenarioRun, scenario_id)
    if not scen:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scenario not found.")
    if scen.user_id != user.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    return serialize_scenario(scen)


@router.post(
    "/{scenario_id}/shocks", response_model=ForecastOut, status_code=status.HTTP_201_CREATED
)
def add_market_shock(
    scenario_id: str,
    body: MarketShockRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ForecastOut:
    scen = db.get(ScenarioRun, scenario_id)
    if not scen:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scenario not found.")
    try:
        _, fct = apply_market_shock(
            db,
            scenario=scen,
            user_id=user.user_id,
            shock_name=body.shock_name,
            price_shock_pct=body.price_shock_pct,
            volatility_multiplier=body.volatility_multiplier,
            sentiment_delta=body.sentiment_delta,
            description=body.description,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ScenarioIsolationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return serialize_forecast(db, fct)


@router.post("/{scenario_id}/withdraw-assumption", response_model=ScenarioOut)
def withdraw_assumption(
    scenario_id: str,
    body: ScenarioWithdrawRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ScenarioOut:
    scen = db.get(ScenarioRun, scenario_id)
    if not scen:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scenario not found.")
    try:
        updated = withdraw_scenario_assumption(
            db,
            scenario=scen,
            user_id=user.user_id,
            claim_id=body.claim_id,
            reason=body.reason,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    return serialize_scenario(updated)
