"""Educational paper-trading portfolio and simulated execution endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import enforce_rate_limit, get_current_user
from app.api.serializers import serialize_portfolio, serialize_trade
from app.db.models import PaperPortfolio, PaperTrade, User
from app.db.session import get_db
from app.schemas.api import PaperPortfolioOut, PaperTradeOut, PaperTradeRequest
from app.services.market_data import resolve_instrument, seed_instruments_if_empty
from app.services.paper_trading import (
    execute_paper_trade,
    get_or_create_baseline_portfolio,
)

router = APIRouter(
    prefix="/portfolios", tags=["Paper Trading"], dependencies=[Depends(enforce_rate_limit)]
)


@router.get("", response_model=list[PaperPortfolioOut])
def list_portfolios(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[PaperPortfolioOut]:
    get_or_create_baseline_portfolio(db, user.user_id)
    rows = db.scalars(
        select(PaperPortfolio)
        .where(PaperPortfolio.user_id == user.user_id)
        .order_by(PaperPortfolio.created_at.asc())
    ).all()
    return [serialize_portfolio(db, p) for p in rows]


@router.post("/trades", response_model=PaperTradeOut, status_code=status.HTTP_201_CREATED)
def submit_paper_trade(
    body: PaperTradeRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PaperTradeOut:
    portfolio = db.get(PaperPortfolio, body.portfolio_id)
    if not portfolio:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Paper portfolio not found."
        )
    if portfolio.user_id != user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to portfolio."
        )

    seed_instruments_if_empty(db)
    inst = resolve_instrument(db, body.instrument_id)
    if not inst:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Instrument not found.")

    trade = execute_paper_trade(
        db,
        portfolio=portfolio,
        instrument=inst,
        side=body.side,
        requested_quantity=body.quantity,
        order_type=body.order_type,
        limit_price=body.limit_price,
    )
    return serialize_trade(trade)


@router.get("/{portfolio_id}/trades", response_model=list[PaperTradeOut])
def list_portfolio_trades(
    portfolio_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[PaperTradeOut]:
    portfolio = db.get(PaperPortfolio, portfolio_id)
    if not portfolio:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Paper portfolio not found."
        )
    if portfolio.user_id != user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to portfolio."
        )
    rows = db.scalars(
        select(PaperTrade)
        .where(PaperTrade.portfolio_id == portfolio_id)
        .order_by(PaperTrade.executed_at.desc())
        .limit(100)
    ).all()
    return [serialize_trade(t) for t in rows]
