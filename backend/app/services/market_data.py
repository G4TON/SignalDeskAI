"""Market-data integration, corporate action normalization, and snapshot fallback."""

import hashlib
import json
import logging
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Instrument, MarketSnapshot
from app.schemas.enums import MarketSessionStatus

logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")

# Public NSE holidays (sample 2026 calendar; extensible via config/feed)
NSE_HOLIDAYS: set[date] = {
    date(2026, 1, 26),
    date(2026, 3, 3),
    date(2026, 3, 26),
    date(2026, 3, 31),
    date(2026, 4, 3),
    date(2026, 4, 14),
    date(2026, 5, 1),
    date(2026, 8, 15),
    date(2026, 10, 2),
    date(2026, 11, 8),
    date(2026, 12, 25),
}

# Curated Indian equity universe with verified ISINs, sectors, and baseline snapshot fallback
SEED_UNIVERSE: list[dict[str, Any]] = [
    {
        "instrument_id": "NSE:TCS",
        "company_id": "COMP_TCS",
        "exchange": "NSE",
        "ticker": "TCS",
        "isin": "INE467B01029",
        "company_name": "Tata Consultancy Services Limited",
        "sector": "Information Technology",
        "status": "ACTIVE",
        "previous_tickers": [],
        "raw_price": 4120.50,
        "adjusted_price": 4120.50,
        "adjustment_basis": "SPLIT_AND_DIVIDEND_ADJUSTED",
        "volume": 2_450_000,
        "avg_daily_volume_20d": 2_300_000,
        "volatility_annualized": 0.19,
        "dividend_yield": 0.015,
        "bid_ask_spread_bps": 6.0,
        "corporate_action_id": "CA_TCS_DIV_2026Q3",
    },
    {
        "instrument_id": "NSE:INFY",
        "company_id": "COMP_INFY",
        "exchange": "NSE",
        "ticker": "INFY",
        "isin": "INE009A01021",
        "company_name": "Infosys Limited",
        "sector": "Information Technology",
        "status": "ACTIVE",
        "previous_tickers": [],
        "raw_price": 1865.25,
        "adjusted_price": 1865.25,
        "adjustment_basis": "SPLIT_AND_DIVIDEND_ADJUSTED",
        "volume": 6_120_000,
        "avg_daily_volume_20d": 5_800_000,
        "volatility_annualized": 0.21,
        "dividend_yield": 0.021,
        "bid_ask_spread_bps": 6.5,
        "corporate_action_id": None,
    },
    {
        "instrument_id": "NSE:HDFCBANK",
        "company_id": "COMP_HDFCBANK",
        "exchange": "NSE",
        "ticker": "HDFCBANK",
        "isin": "INE040A01034",
        "company_name": "HDFC Bank Limited",
        "sector": "Banking & Financial Services",
        "status": "ACTIVE",
        "previous_tickers": [],
        "raw_price": 1742.80,
        "adjusted_price": 1742.80,
        "adjustment_basis": "SPLIT_AND_DIVIDEND_ADJUSTED",
        "volume": 14_200_000,
        "avg_daily_volume_20d": 13_500_000,
        "volatility_annualized": 0.18,
        "dividend_yield": 0.011,
        "bid_ask_spread_bps": 5.0,
        "corporate_action_id": None,
    },
    {
        "instrument_id": "NSE:RELIANCE",
        "company_id": "COMP_RELIANCE",
        "exchange": "NSE",
        "ticker": "RELIANCE",
        "isin": "INE002A01018",
        "company_name": "Reliance Industries Limited",
        "sector": "Energy & Conglomerate",
        "status": "ACTIVE",
        "previous_tickers": [],
        "raw_price": 1318.40,
        "adjusted_price": 1318.40,
        "adjustment_basis": "SPLIT_AND_DIVIDEND_ADJUSTED",
        "volume": 9_800_000,
        "avg_daily_volume_20d": 9_100_000,
        "volatility_annualized": 0.22,
        "dividend_yield": 0.004,
        "bid_ask_spread_bps": 5.5,
        "corporate_action_id": "CA_RIL_BONUS_2024",
    },
    {
        "instrument_id": "NSE:ICICIBANK",
        "company_id": "COMP_ICICIBANK",
        "exchange": "NSE",
        "ticker": "ICICIBANK",
        "isin": "INE090A01021",
        "company_name": "ICICI Bank Limited",
        "sector": "Banking & Financial Services",
        "status": "ACTIVE",
        "previous_tickers": [],
        "raw_price": 1295.10,
        "adjusted_price": 1295.10,
        "adjustment_basis": "SPLIT_AND_DIVIDEND_ADJUSTED",
        "volume": 10_400_000,
        "avg_daily_volume_20d": 9_900_000,
        "volatility_annualized": 0.20,
        "dividend_yield": 0.008,
        "bid_ask_spread_bps": 6.0,
        "corporate_action_id": None,
    },
    {
        "instrument_id": "NSE:SUNPHARMA",
        "company_id": "COMP_SUNPHARMA",
        "exchange": "NSE",
        "ticker": "SUNPHARMA",
        "isin": "INE044A01036",
        "company_name": "Sun Pharmaceutical Industries Limited",
        "sector": "Pharmaceuticals",
        "status": "ACTIVE",
        "previous_tickers": [],
        "raw_price": 1824.60,
        "adjusted_price": 1824.60,
        "adjustment_basis": "SPLIT_AND_DIVIDEND_ADJUSTED",
        "volume": 2_100_000,
        "avg_daily_volume_20d": 2_050_000,
        "volatility_annualized": 0.23,
        "dividend_yield": 0.007,
        "bid_ask_spread_bps": 7.5,
        "corporate_action_id": None,
    },
    {
        "instrument_id": "NSE:ITC",
        "company_id": "COMP_ITC",
        "exchange": "NSE",
        "ticker": "ITC",
        "isin": "INE154A01025",
        "company_name": "ITC Limited",
        "sector": "FMCG",
        "status": "ACTIVE",
        "previous_tickers": [],
        "raw_price": 478.90,
        "adjusted_price": 478.90,
        "adjustment_basis": "SPLIT_AND_DIVIDEND_ADJUSTED",
        "volume": 15_300_000,
        "avg_daily_volume_20d": 14_800_000,
        "volatility_annualized": 0.16,
        "dividend_yield": 0.029,
        "bid_ask_spread_bps": 5.0,
        "corporate_action_id": "CA_ITC_HOTEL_DEMERGER",
    },
    {
        "instrument_id": "NSE:ZOMATO",
        "company_id": "COMP_ETERNAL",
        "exchange": "NSE",
        "ticker": "ETERNAL",
        "isin": "INE758T01015",
        "company_name": "Eternal Limited (formerly Zomato Limited)",
        "sector": "Consumer Tech",
        "status": "ACTIVE",
        "previous_tickers": ["ZOMATO"],
        "raw_price": 248.30,
        "adjusted_price": 248.30,
        "adjustment_basis": "SPLIT_AND_DIVIDEND_ADJUSTED",
        "volume": 28_500_000,
        "avg_daily_volume_20d": 26_000_000,
        "volatility_annualized": 0.36,
        "dividend_yield": 0.0,
        "bid_ask_spread_bps": 10.0,
        "corporate_action_id": "CA_ETERNAL_RENAME_2025",
    },
]


@dataclass
class ProviderQuote:
    provider: str
    source_url: str
    raw_price: float
    adjusted_price: float
    adjustment_basis: str
    volume: int
    event_time: datetime
    published_at: datetime
    updated_at: datetime
    fetched_at: datetime
    source_version: str
    is_cached_fallback: bool
    avg_daily_volume_20d: int
    volatility_annualized: float
    dividend_yield: float
    bid_ask_spread_bps: float
    corporate_action_id: str | None
    is_halted: bool = False
    circuit_limit_hit: bool = False


class ProviderCircuitBreaker:
    """Simple thread-local/in-process circuit breaker for flaky market data providers."""

    def __init__(self, failure_threshold: int = 3, cooldown_seconds: float = 60.0) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._failures: dict[str, int] = {}
        self._open_until: dict[str, float] = {}

    def is_open(self, provider: str) -> bool:
        until = self._open_until.get(provider, 0.0)
        if until > time.monotonic():
            return True
        if provider in self._open_until and until <= time.monotonic():
            self._open_until.pop(provider, None)
            self._failures[provider] = 0
        return False

    def record_success(self, provider: str) -> None:
        self._failures[provider] = 0
        self._open_until.pop(provider, None)

    def record_failure(self, provider: str) -> None:
        count = self._failures.get(provider, 0) + 1
        self._failures[provider] = count
        if count >= self.failure_threshold:
            self._open_until[provider] = time.monotonic() + self.cooldown_seconds


_CIRCUIT_BREAKER = ProviderCircuitBreaker()


def determine_market_session_status(
    now_utc: datetime | None = None,
    *,
    instrument_status: str = "ACTIVE",
    is_halted: bool = False,
) -> MarketSessionStatus:
    """Determine NSE trading session status in IST, handling holidays and suspensions."""
    if instrument_status in {"SUSPENDED", "DELISTED"}:
        return MarketSessionStatus.SUSPENDED
    if is_halted:
        return MarketSessionStatus.HALTED
    now_ist = (now_utc or datetime.now(UTC)).astimezone(IST)
    if now_ist.date() in NSE_HOLIDAYS or now_ist.weekday() >= 5:
        return MarketSessionStatus.HOLIDAY
    minutes = now_ist.hour * 60 + now_ist.minute
    if 9 * 60 <= minutes < 9 * 60 + 15:
        return MarketSessionStatus.PRE_OPEN
    if 9 * 60 + 15 <= minutes <= 15 * 60 + 30:
        return MarketSessionStatus.OPEN
    return MarketSessionStatus.CLOSED


def seed_instruments_if_empty(db: Session) -> None:
    """Populate the curated Indian stock universe if the instruments table is empty."""
    existing = db.scalar(select(Instrument.instrument_id).limit(1))
    if existing:
        return
    for item in SEED_UNIVERSE:
        db.add(
            Instrument(
                instrument_id=item["instrument_id"],
                company_id=item["company_id"],
                exchange=item["exchange"],
                ticker=item["ticker"],
                isin=item["isin"],
                company_name=item["company_name"],
                sector=item["sector"],
                status=item["status"],
                previous_tickers=item["previous_tickers"],
            )
        )
    db.flush()


def resolve_instrument(db: Session, query: str) -> Instrument | None:
    """Resolve an instrument strictly by instrument_id, ISIN, exact ticker, or previous ticker.

    Refuses fuzzy company-name matching to avoid misidentifying similarly named companies.
    """
    cleaned = query.strip().upper()
    inst = db.scalar(
        select(Instrument).where(
            (Instrument.instrument_id == cleaned)
            | (Instrument.isin == cleaned)
            | (Instrument.ticker == cleaned)
        )
    )
    if inst:
        return inst
    # Check previous tickers for renamed companies (e.g., ZOMATO -> ETERNAL)
    all_inst = db.scalars(select(Instrument)).all()
    for candidate in all_inst:
        if cleaned in [t.upper() for t in (candidate.previous_tickers or [])]:
            return candidate
    return None


def _fetch_yfinance_quote(instrument: Instrument, timeout_seconds: float) -> ProviderQuote | None:
    """Fetch quote from unofficial Yahoo Finance interface (yfinance) for NSE (.NS) ticker."""
    if _CIRCUIT_BREAKER.is_open("yfinance"):
        return None
    try:
        import yfinance as yf  # local import to keep startup fast

        yf_symbol = (
            f"{instrument.ticker}.NS" if instrument.exchange == "NSE" else f"{instrument.ticker}.BO"
        )
        ticker_obj = yf.Ticker(yf_symbol)
        hist = ticker_obj.history(
            period="1mo", interval="1d", auto_adjust=False, timeout=timeout_seconds
        )
        if hist is None or hist.empty:
            raise ValueError(f"Empty yfinance history for {yf_symbol}")

        closes = hist["Close"].dropna()
        if closes.empty:
            raise ValueError("No valid closing price in yfinance response")

        raw_price = float(closes.iloc[-1])
        if raw_price <= 0:
            raise ValueError("Non-positive price from yfinance")

        adj_series = hist["Adj Close"].dropna() if "Adj Close" in hist else closes
        adjusted_price = float(adj_series.iloc[-1]) if not adj_series.empty else raw_price
        volume = (
            int(hist["Volume"].dropna().iloc[-1])
            if "Volume" in hist and not hist["Volume"].dropna().empty
            else 0
        )
        avg_vol = (
            int(hist["Volume"].dropna().tail(20).mean())
            if "Volume" in hist and not hist["Volume"].dropna().empty
            else volume
        )

        returns = closes.pct_change().dropna()
        vol_ann = float(returns.std() * (252**0.5)) if len(returns) >= 5 else 0.22
        vol_ann = max(0.08, min(1.50, vol_ann))

        last_ts = closes.index[-1].to_pydatetime()
        if last_ts.tzinfo is None:
            last_ts = last_ts.replace(tzinfo=UTC)
        now = datetime.now(UTC)

        _CIRCUIT_BREAKER.record_success("yfinance")
        return ProviderQuote(
            provider="yfinance",
            source_url=f"https://finance.yahoo.com/quote/{yf_symbol}",
            raw_price=round(raw_price, 2),
            adjusted_price=round(adjusted_price, 2),
            adjustment_basis="SPLIT_AND_DIVIDEND_ADJUSTED",
            volume=max(0, volume),
            event_time=last_ts.astimezone(UTC),
            published_at=last_ts.astimezone(UTC),
            updated_at=now,
            fetched_at=now,
            source_version=f"yf-{last_ts.strftime('%Y%m%d')}",
            is_cached_fallback=False,
            avg_daily_volume_20d=max(1000, avg_vol),
            volatility_annualized=round(vol_ann, 4),
            dividend_yield=0.01,
            bid_ask_spread_bps=8.0,
            corporate_action_id=None,
        )
    except Exception as exc:
        logger.warning("yfinance fetch failed for %s: %s", instrument.ticker, exc)
        _CIRCUIT_BREAKER.record_failure("yfinance")
        return None


def _fetch_nse_public_quote(instrument: Instrument, timeout_seconds: float) -> ProviderQuote | None:
    """Attempt official NSE public quote endpoint with bounded timeout (falls back cleanly)."""
    if instrument.exchange != "NSE" or _CIRCUIT_BREAKER.is_open("nse_public"):
        return None
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) SignalDeskAI/1.0",
            "Accept": "application/json",
            "Referer": "https://www.nseindia.com/",
        }
        with httpx.Client(timeout=timeout_seconds, follow_redirects=False) as client:
            resp = client.get(
                f"https://www.nseindia.com/api/quote-equity?symbol={instrument.ticker}",
                headers=headers,
            )
            if resp.status_code != 200:
                raise ValueError(f"NSE public endpoint returned HTTP {resp.status_code}")
            data = resp.json()
            price_info = data.get("priceInfo") or {}
            last_price = float(price_info.get("lastPrice", 0))
            if last_price <= 0:
                raise ValueError("Missing positive lastPrice from NSE response")
            upper_cp = float(price_info.get("upperCP") or 0)
            lower_cp = float(price_info.get("lowerCP") or 0)
            circuit_hit = (upper_cp > 0 and last_price >= upper_cp) or (
                lower_cp > 0 and last_price <= lower_cp
            )
            now = datetime.now(UTC)
            _CIRCUIT_BREAKER.record_success("nse_public")
            return ProviderQuote(
                provider="nse_public",
                source_url=f"https://www.nseindia.com/get-quotes/equity?symbol={instrument.ticker}",
                raw_price=round(last_price, 2),
                adjusted_price=round(last_price, 2),
                adjustment_basis="EXCHANGE_LAST_TRADED",
                volume=int((data.get("preOpenMarket") or {}).get("totalTradedVolume") or 0),
                event_time=now,
                published_at=now,
                updated_at=now,
                fetched_at=now,
                source_version=f"nse-{now.strftime('%Y%m%d%H%M')}",
                is_cached_fallback=False,
                avg_daily_volume_20d=2_000_000,
                volatility_annualized=0.22,
                dividend_yield=0.01,
                bid_ask_spread_bps=6.0,
                corporate_action_id=None,
                circuit_limit_hit=circuit_hit,
            )
    except Exception as exc:
        logger.info("NSE public fetch unavailable for %s: %s", instrument.ticker, exc)
        _CIRCUIT_BREAKER.record_failure("nse_public")
        return None


def _get_labelled_snapshot_fallback(db: Session, instrument: Instrument) -> ProviderQuote:
    """Return latest stored snapshot or curated fallback explicitly marked is_cached_fallback=True."""
    latest = db.scalar(
        select(MarketSnapshot)
        .where(MarketSnapshot.instrument_id == instrument.instrument_id)
        .order_by(MarketSnapshot.fetched_at.desc())
        .limit(1)
    )
    now = datetime.now(UTC)
    if latest:
        return ProviderQuote(
            provider=f"{latest.provider}:cached_snapshot",
            source_url=latest.source_url,
            raw_price=latest.raw_price,
            adjusted_price=latest.adjusted_price,
            adjustment_basis=latest.adjustment_basis,
            volume=latest.volume,
            event_time=latest.event_time,
            published_at=latest.published_at,
            updated_at=latest.updated_at,
            fetched_at=now,
            source_version=latest.source_version,
            is_cached_fallback=True,
            avg_daily_volume_20d=latest.avg_daily_volume_20d,
            volatility_annualized=latest.volatility_annualized,
            dividend_yield=latest.dividend_yield,
            bid_ask_spread_bps=latest.bid_ask_spread_bps,
            corporate_action_id=latest.corporate_action_id,
            is_halted=latest.is_halted,
            circuit_limit_hit=latest.circuit_limit_hit,
        )

    seed = next((s for s in SEED_UNIVERSE if s["instrument_id"] == instrument.instrument_id), None)
    if not seed:
        raise ValueError(
            f"No market data or fallback snapshot available for {instrument.instrument_id}"
        )

    ref_time = now - timedelta(hours=1)
    return ProviderQuote(
        provider="snapshot_fallback",
        source_url=f"https://www.nseindia.com/get-quotes/equity?symbol={instrument.ticker}",
        raw_price=float(seed["raw_price"]),
        adjusted_price=float(seed["adjusted_price"]),
        adjustment_basis=str(seed["adjustment_basis"]),
        volume=int(seed["volume"]),
        event_time=ref_time,
        published_at=ref_time,
        updated_at=ref_time,
        fetched_at=now,
        source_version="labelled-baseline-snapshot-v1",
        is_cached_fallback=True,
        avg_daily_volume_20d=int(seed["avg_daily_volume_20d"]),
        volatility_annualized=float(seed["volatility_annualized"]),
        dividend_yield=float(seed["dividend_yield"]),
        bid_ask_spread_bps=float(seed["bid_ask_spread_bps"]),
        corporate_action_id=seed.get("corporate_action_id"),
    )


def _check_provider_consistency(primary: ProviderQuote, secondary: ProviderQuote) -> bool:
    """Guard against silent incompatible series or unexplained >5% cross-provider divergence."""
    if primary.adjustment_basis != secondary.adjustment_basis:
        return False
    diff_ratio = abs(primary.adjusted_price - secondary.adjusted_price) / max(
        primary.adjusted_price, 1e-6
    )
    return diff_ratio <= 0.05


def capture_market_snapshot(
    db: Session,
    instrument: Instrument,
    *,
    force_snapshot_fallback: bool = False,
) -> MarketSnapshot:
    """Collect current or labelled-fallback market data and persist an immutable snapshot."""
    settings = get_settings()
    mode = "snapshot_only" if force_snapshot_fallback else settings.market_data_mode

    quote: ProviderQuote | None = None
    if mode != "snapshot_only":
        for _attempt in range(settings.provider_max_retries):
            quote = _fetch_yfinance_quote(instrument, settings.provider_timeout_seconds)
            if quote is not None:
                break
        if quote is not None:
            nse_quote = _fetch_nse_public_quote(instrument, settings.provider_timeout_seconds)
            if nse_quote is not None and not _check_provider_consistency(quote, nse_quote):
                logger.warning(
                    "Cross-provider price/basis mismatch for %s; preferring exchange quote %s",
                    instrument.ticker,
                    nse_quote.raw_price,
                )
                quote = nse_quote
        else:
            quote = _fetch_nse_public_quote(instrument, settings.provider_timeout_seconds)

    if quote is None:
        if mode == "live":
            raise RuntimeError(f"Live market data unavailable for {instrument.instrument_id}")
        quote = _get_labelled_snapshot_fallback(db, instrument)

    now = datetime.now(UTC)
    session_status = determine_market_session_status(
        now,
        instrument_status=instrument.status,
        is_halted=quote.is_halted,
    )
    payload_for_hash = {
        "instrument_id": instrument.instrument_id,
        "provider": quote.provider,
        "raw_price": quote.raw_price,
        "adjusted_price": quote.adjusted_price,
        "adjustment_basis": quote.adjustment_basis,
        "volume": quote.volume,
        "event_time": quote.event_time.isoformat(),
        "source_version": quote.source_version,
    }
    snapshot_hash = hashlib.sha256(
        json.dumps(payload_for_hash, sort_keys=True).encode("utf-8")
    ).hexdigest()

    snap = MarketSnapshot(
        instrument_id=instrument.instrument_id,
        company_id=instrument.company_id,
        exchange=instrument.exchange,
        ticker=instrument.ticker,
        isin=instrument.isin,
        provider=quote.provider,
        source_url=quote.source_url,
        event_time=quote.event_time,
        published_at=quote.published_at,
        updated_at=quote.updated_at,
        fetched_at=quote.fetched_at,
        timestamp_utc=now,
        currency="INR",
        raw_price=quote.raw_price,
        adjusted_price=quote.adjusted_price,
        adjustment_basis=quote.adjustment_basis,
        volume=quote.volume,
        corporate_action_id=quote.corporate_action_id,
        source_version=quote.source_version,
        is_cached_fallback=quote.is_cached_fallback,
        market_session_status=session_status.value,
        is_halted=quote.is_halted,
        circuit_limit_hit=quote.circuit_limit_hit,
        avg_daily_volume_20d=quote.avg_daily_volume_20d,
        volatility_annualized=quote.volatility_annualized,
        dividend_yield=quote.dividend_yield,
        bid_ask_spread_bps=quote.bid_ask_spread_bps,
        snapshot_hash=snapshot_hash,
        is_immutable=True,
    )
    db.add(snap)
    db.flush()
    return snap
