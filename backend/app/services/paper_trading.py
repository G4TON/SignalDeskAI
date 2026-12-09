"""Paper-trading simulation and portfolio risk engine (educational simulation only)."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Instrument,
    MarketSnapshot,
    PaperPortfolio,
    PaperPosition,
    PaperTrade,
)
from app.schemas.enums import RunScope, TradeExecutionStatus, TradeSide
from app.services.audit import record_audit_event
from app.services.market_data import capture_market_snapshot

MAX_SINGLE_POSITION_PCT = 0.20
MAX_SECTOR_EXPOSURE_PCT = 0.35
MAX_PORTFOLIO_DRAWDOWN_PCT = 0.15
MAX_ADV_PARTICIPATION = 0.01  # max 1% of 20-day average daily volume per order


def get_or_create_baseline_portfolio(db: Session, user_id: str) -> PaperPortfolio:
    """Return user's isolated BASELINE paper portfolio."""
    portfolio = db.scalar(
        select(PaperPortfolio).where(
            PaperPortfolio.user_id == user_id,
            PaperPortfolio.run_scope == RunScope.BASELINE.value,
            PaperPortfolio.scenario_id.is_(None),
        )
    )
    if not portfolio:
        portfolio = PaperPortfolio(
            user_id=user_id,
            run_scope=RunScope.BASELINE.value,
            scenario_id=None,
            initial_capital=1_000_000.0,
            available_cash=1_000_000.0,
            peak_equity=1_000_000.0,
        )
        db.add(portfolio)
        db.flush()
    return portfolio


def compute_portfolio_valuation(
    db: Session, portfolio: PaperPortfolio
) -> tuple[float, float, list[dict[str, Any]]]:
    """Compute current equity, drawdown, and position valuations using latest snapshots."""
    positions = list(
        db.scalars(
            select(PaperPosition).where(PaperPosition.portfolio_id == portfolio.portfolio_id)
        ).all()
    )
    pos_views: list[dict[str, Any]] = []
    holdings_value = 0.0

    for pos in positions:
        if pos.quantity <= 0:
            continue
        latest_snap = db.scalar(
            select(MarketSnapshot)
            .where(MarketSnapshot.instrument_id == pos.instrument_id)
            .order_by(MarketSnapshot.fetched_at.desc())
            .limit(1)
        )
        mark_price = latest_snap.raw_price if latest_snap else pos.average_price
        mv = round(pos.quantity * mark_price, 2)
        pnl = round((mark_price - pos.average_price) * pos.quantity, 2)
        holdings_value += mv
        pos_views.append(
            {
                "instrument_id": pos.instrument_id,
                "ticker": pos.ticker,
                "sector": pos.sector,
                "quantity": pos.quantity,
                "average_price": round(pos.average_price, 2),
                "market_value": mv,
                "unrealized_pnl": pnl,
            }
        )

    total_equity = round(portfolio.available_cash + holdings_value, 2)
    if total_equity > portfolio.peak_equity:
        portfolio.peak_equity = total_equity
    drawdown_pct = round(
        max(0.0, (portfolio.peak_equity - total_equity) / max(portfolio.peak_equity, 1.0)), 4
    )
    return total_equity, drawdown_pct, pos_views


def _calculate_indian_delivery_charges(notional: float, side: TradeSide) -> float:
    """Estimate realistic Indian equity delivery fees & taxes (INR)."""
    brokerage = min(20.0, notional * 0.0005)
    stt = notional * 0.001
    exchange_txn = notional * 0.0000325
    sebi = notional * 0.000001
    stamp_duty = notional * 0.00015 if side == TradeSide.BUY else 0.0
    gst = 0.18 * (brokerage + exchange_txn + sebi)
    return round(brokerage + stt + exchange_txn + sebi + stamp_duty + gst, 2)


def _record_rejected_trade(
    db: Session,
    *,
    portfolio: PaperPortfolio,
    instrument: Instrument,
    snapshot: MarketSnapshot,
    side: TradeSide,
    requested_quantity: int,
    reason: str,
    assumptions: dict[str, Any],
) -> PaperTrade:
    trade = PaperTrade(
        portfolio_id=portfolio.portfolio_id,
        instrument_id=instrument.instrument_id,
        ticker=instrument.ticker,
        side=side.value,
        requested_quantity=requested_quantity,
        executed_quantity=0,
        execution_status=TradeExecutionStatus.REJECTED.value,
        reference_price=snapshot.raw_price,
        execution_price=snapshot.raw_price,
        estimated_fees_and_taxes=0.0,
        slippage_cost=0.0,
        spread_cost=0.0,
        rejection_reason=reason,
        execution_assumptions=assumptions,
        snapshot_id=snapshot.snapshot_id,
    )
    db.add(trade)
    db.flush()
    record_audit_event(
        db,
        action="PAPER_TRADE_REJECTED",
        resource_type="paper_trade",
        resource_id=trade.trade_id,
        actor_user_id=portfolio.user_id,
        run_scope=portfolio.run_scope,
        payload_summary={"reason": reason, "ticker": instrument.ticker, "qty": requested_quantity},
    )
    return trade


def execute_paper_trade(
    db: Session,
    *,
    portfolio: PaperPortfolio,
    instrument: Instrument,
    side: TradeSide,
    requested_quantity: int,
    order_type: str = "MARKET",
    limit_price: float | None = None,
) -> PaperTrade:
    """Simulate a paper trade with risk limits, liquidity partial fills, spread, slippage, and taxes."""
    snapshot = capture_market_snapshot(db, instrument)
    ref_price = snapshot.raw_price

    assumptions: dict[str, Any] = {
        "simulation_only": True,
        "provider": snapshot.provider,
        "is_cached_fallback": snapshot.is_cached_fallback,
        "order_type": order_type,
        "limit_price": limit_price,
        "bid_ask_spread_bps": snapshot.bid_ask_spread_bps,
        "adv_20d": snapshot.avg_daily_volume_20d,
        "max_adv_participation": MAX_ADV_PARTICIPATION,
    }

    if instrument.status != "ACTIVE" or instrument.delisted_at is not None:
        return _record_rejected_trade(
            db,
            portfolio=portfolio,
            instrument=instrument,
            snapshot=snapshot,
            side=side,
            requested_quantity=requested_quantity,
            reason=f"Instrument is {instrument.status}; trading disabled.",
            assumptions=assumptions,
        )

    if snapshot.is_halted or snapshot.circuit_limit_hit:
        return _record_rejected_trade(
            db,
            portfolio=portfolio,
            instrument=instrument,
            snapshot=snapshot,
            side=side,
            requested_quantity=requested_quantity,
            reason="Trading halt or circuit limit active on instrument.",
            assumptions=assumptions,
        )

    if order_type == "LIMIT":
        if limit_price is None:
            return _record_rejected_trade(
                db,
                portfolio=portfolio,
                instrument=instrument,
                snapshot=snapshot,
                side=side,
                requested_quantity=requested_quantity,
                reason="Limit order requires a positive limit_price.",
                assumptions=assumptions,
            )
        if (side == TradeSide.BUY and limit_price < ref_price * 0.995) or (
            side == TradeSide.SELL and limit_price > ref_price * 1.005
        ):
            return _record_rejected_trade(
                db,
                portfolio=portfolio,
                instrument=instrument,
                snapshot=snapshot,
                side=side,
                requested_quantity=requested_quantity,
                reason=f"Limit price ₹{limit_price:.2f} did not cross simulated market price ₹{ref_price:.2f}.",
                assumptions=assumptions,
            )

    total_equity, drawdown_pct, pos_views = compute_portfolio_valuation(db, portfolio)

    # Liquidity & partial fill constraint
    max_fillable = max(1, int(snapshot.avg_daily_volume_20d * MAX_ADV_PARTICIPATION))
    exec_qty = min(requested_quantity, max_fillable)

    # Half-spread + market-impact slippage
    half_spread_ratio = (snapshot.bid_ask_spread_bps / 2.0) / 10_000.0
    impact_ratio = 0.0005 + 0.001 * (exec_qty / max(1, max_fillable))
    direction = 1.0 if side == TradeSide.BUY else -1.0
    exec_price = round(ref_price * (1.0 + direction * (half_spread_ratio + impact_ratio)), 2)
    notional = round(exec_qty * exec_price, 2)
    spread_cost = round(exec_qty * ref_price * half_spread_ratio, 2)
    slippage_cost = round(exec_qty * ref_price * impact_ratio, 2)
    fees_taxes = _calculate_indian_delivery_charges(notional, side)

    existing_pos = db.scalar(
        select(PaperPosition).where(
            PaperPosition.portfolio_id == portfolio.portfolio_id,
            PaperPosition.instrument_id == instrument.instrument_id,
        )
    )

    if side == TradeSide.BUY:
        if drawdown_pct >= MAX_PORTFOLIO_DRAWDOWN_PCT:
            return _record_rejected_trade(
                db,
                portfolio=portfolio,
                instrument=instrument,
                snapshot=snapshot,
                side=side,
                requested_quantity=requested_quantity,
                reason=f"Drawdown limit reached ({drawdown_pct:.1%} >= {MAX_PORTFOLIO_DRAWDOWN_PCT:.0%}); new BUY orders blocked.",
                assumptions=assumptions,
            )

        total_outlay = notional + fees_taxes
        if total_outlay > portfolio.available_cash:
            return _record_rejected_trade(
                db,
                portfolio=portfolio,
                instrument=instrument,
                snapshot=snapshot,
                side=side,
                requested_quantity=requested_quantity,
                reason=f"Insufficient virtual cash: required ₹{total_outlay:,.2f}, available ₹{portfolio.available_cash:,.2f}.",
                assumptions=assumptions,
            )

        current_inst_val = sum(
            p["market_value"] for p in pos_views if p["instrument_id"] == instrument.instrument_id
        )
        if (current_inst_val + notional) / max(total_equity, 1.0) > MAX_SINGLE_POSITION_PCT:
            return _record_rejected_trade(
                db,
                portfolio=portfolio,
                instrument=instrument,
                snapshot=snapshot,
                side=side,
                requested_quantity=requested_quantity,
                reason=f"Position-size limit exceeded (max {MAX_SINGLE_POSITION_PCT:.0%} of equity per stock).",
                assumptions=assumptions,
            )

        current_sector_val = sum(
            p["market_value"] for p in pos_views if p["sector"] == instrument.sector
        )
        if (current_sector_val + notional) / max(total_equity, 1.0) > MAX_SECTOR_EXPOSURE_PCT:
            return _record_rejected_trade(
                db,
                portfolio=portfolio,
                instrument=instrument,
                snapshot=snapshot,
                side=side,
                requested_quantity=requested_quantity,
                reason=f"Sector exposure limit exceeded (max {MAX_SECTOR_EXPOSURE_PCT:.0%} in {instrument.sector}).",
                assumptions=assumptions,
            )

        portfolio.available_cash = round(portfolio.available_cash - total_outlay, 2)
        if existing_pos:
            new_qty = existing_pos.quantity + exec_qty
            existing_pos.average_price = round(
                ((existing_pos.average_price * existing_pos.quantity) + (exec_price * exec_qty))
                / new_qty,
                2,
            )
            existing_pos.quantity = new_qty
            existing_pos.updated_at = datetime.now(UTC)
        else:
            db.add(
                PaperPosition(
                    portfolio_id=portfolio.portfolio_id,
                    instrument_id=instrument.instrument_id,
                    ticker=instrument.ticker,
                    sector=instrument.sector,
                    quantity=exec_qty,
                    average_price=exec_price,
                )
            )
    else:  # SELL
        if not existing_pos or existing_pos.quantity <= 0:
            return _record_rejected_trade(
                db,
                portfolio=portfolio,
                instrument=instrument,
                snapshot=snapshot,
                side=side,
                requested_quantity=requested_quantity,
                reason="No open paper position to sell.",
                assumptions=assumptions,
            )
        exec_qty = min(exec_qty, existing_pos.quantity)
        notional = round(exec_qty * exec_price, 2)
        fees_taxes = _calculate_indian_delivery_charges(notional, side)
        portfolio.available_cash = round(
            portfolio.available_cash + max(0.0, notional - fees_taxes), 2
        )
        existing_pos.quantity -= exec_qty
        existing_pos.updated_at = datetime.now(UTC)

    status = (
        TradeExecutionStatus.PARTIAL_FILL
        if exec_qty < requested_quantity
        else TradeExecutionStatus.FILLED
    )
    trade = PaperTrade(
        portfolio_id=portfolio.portfolio_id,
        instrument_id=instrument.instrument_id,
        ticker=instrument.ticker,
        side=side.value,
        requested_quantity=requested_quantity,
        executed_quantity=exec_qty,
        execution_status=status.value,
        reference_price=ref_price,
        execution_price=exec_price,
        estimated_fees_and_taxes=fees_taxes,
        slippage_cost=slippage_cost,
        spread_cost=spread_cost,
        rejection_reason=None,
        execution_assumptions={**assumptions, "max_fillable_adv_qty": max_fillable},
        snapshot_id=snapshot.snapshot_id,
    )
    db.add(trade)
    db.flush()

    record_audit_event(
        db,
        action="PAPER_TRADE_EXECUTED",
        resource_type="paper_trade",
        resource_id=trade.trade_id,
        actor_user_id=portfolio.user_id,
        run_scope=portfolio.run_scope,
        payload_summary={
            "side": side.value,
            "ticker": instrument.ticker,
            "status": status.value,
            "executed_qty": exec_qty,
            "exec_price": exec_price,
        },
    )
    return trade
