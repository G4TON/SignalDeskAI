"""Tests for scenario isolation, paper trading risk, reliability, audit chain, backup, and OpenAPI."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

from app.db.models import AuditLog
from app.db.session import backup_sqlite_database, restore_sqlite_database
from app.main import app as fastapi_app
from app.services.audit import verify_audit_chain
from tests.conftest import register_and_auth


def test_scenario_isolation_market_shock_and_withdrawal(client) -> None:
    headers = register_and_auth(client, "scen@example.com")
    base_fct = client.post(
        "/api/v1/forecasts/NSE:TCS/rerun",
        headers=headers,
        json={"forecast_horizon": "30D", "return_definition": "TOTAL_RETURN"},
    ).json()

    scen = client.post(
        "/api/v1/scenarios",
        headers=headers,
        json={
            "name": "IT Slowdown Shock",
            "baseline_forecast_id": base_fct["forecast_id"],
            "included_claim_ids": [],
        },
    ).json()

    shock_fct = client.post(
        f"/api/v1/scenarios/{scen['scenario_id']}/shocks",
        headers=headers,
        json={
            "shock_name": "Tariff Shock",
            "price_shock_pct": -0.10,
            "volatility_multiplier": 1.8,
            "sentiment_delta": -0.35,
            "description": "Hypothetical export tariff shock.",
        },
    )
    assert shock_fct.status_code == 201
    shocked = shock_fct.json()
    assert shocked["run_scope"] == "SCENARIO"
    assert shocked["baseline_forecast_id"] == base_fct["forecast_id"]
    assert shocked["starting_price"] < base_fct["starting_price"]
    assert shocked["expected_return"] < base_fct["expected_return"]

    # Baseline forecast must remain completely untouched
    base_after = client.get(f"/api/v1/forecasts/{base_fct['forecast_id']}", headers=headers).json()
    assert base_after["starting_price"] == base_fct["starting_price"]
    assert base_after["expected_return"] == base_fct["expected_return"]

    # Withdraw assumption -> invalidates scenario and prevents further shocks
    wd = client.post(
        f"/api/v1/scenarios/{scen['scenario_id']}/withdraw-assumption",
        headers=headers,
        json={"reason": "Assumption withdrawn by user."},
    )
    assert wd.status_code == 200
    assert wd.json()["status"] == "INVALIDATED"

    after_wd = client.post(
        f"/api/v1/scenarios/{scen['scenario_id']}/shocks",
        headers=headers,
        json={
            "shock_name": "Another Shock",
            "price_shock_pct": -0.05,
            "volatility_multiplier": 1.2,
            "sentiment_delta": -0.1,
            "description": "Should fail on invalidated scenario.",
        },
    )
    assert after_wd.status_code == 400


def test_paper_trading_risk_limits_partial_fill_and_isolation(client, db_session) -> None:
    headers = register_and_auth(client, "trader@example.com")
    portfolios = client.get("/api/v1/portfolios", headers=headers).json()
    base_pid = portfolios[0]["portfolio_id"]

    # Buy within 20% single-position limit (ITC ~ ₹478.90 -> 200 shares ~ ₹95,780 < 20% of ₹1M)
    ok_buy = client.post(
        "/api/v1/portfolios/trades",
        headers=headers,
        json={"portfolio_id": base_pid, "instrument_id": "NSE:ITC", "side": "BUY", "quantity": 200},
    )
    assert ok_buy.status_code == 201
    t = ok_buy.json()
    assert t["execution_status"] == "FILLED"
    assert t["estimated_fees_and_taxes"] > 0
    assert t["slippage_cost"] > 0

    # Exceeding 20% single-position limit is rejected (e.g. 600 shares of TCS ~ ₹2.47M)
    too_big = client.post(
        "/api/v1/portfolios/trades",
        headers=headers,
        json={"portfolio_id": base_pid, "instrument_id": "NSE:TCS", "side": "BUY", "quantity": 600},
    )
    assert too_big.status_code == 201
    assert too_big.json()["execution_status"] == "REJECTED"

    # Sector exposure limit (>35% in Banking: HDFCBANK 110 + ICICIBANK 150)
    b1 = client.post(
        "/api/v1/portfolios/trades",
        headers=headers,
        json={
            "portfolio_id": base_pid,
            "instrument_id": "NSE:HDFCBANK",
            "side": "BUY",
            "quantity": 110,
        },
    )
    assert b1.json()["execution_status"] == "FILLED"
    b2 = client.post(
        "/api/v1/portfolios/trades",
        headers=headers,
        json={
            "portfolio_id": base_pid,
            "instrument_id": "NSE:ICICIBANK",
            "side": "BUY",
            "quantity": 150,
        },
    )
    assert b2.json()["execution_status"] == "REJECTED"
    assert "Sector exposure limit" in b2.json()["rejection_reason"]

    # Test PARTIAL_FILL when requested qty exceeds 1% of 20-day ADV
    from app.db.models import MarketSnapshot

    sun_snap = (
        db_session.query(MarketSnapshot)
        .filter(MarketSnapshot.instrument_id == "NSE:SUNPHARMA")
        .order_by(MarketSnapshot.fetched_at.desc())
        .first()
    )
    if sun_snap is None:
        client.get("/api/v1/instruments/NSE:SUNPHARMA/market-data?use_fallback_only=true")
        sun_snap = (
            db_session.query(MarketSnapshot)
            .filter(MarketSnapshot.instrument_id == "NSE:SUNPHARMA")
            .order_by(MarketSnapshot.fetched_at.desc())
            .first()
        )
    sun_snap.avg_daily_volume_20d = 2000  # 1% ADV = 20 shares max fill
    db_session.commit()

    partial = client.post(
        "/api/v1/portfolios/trades",
        headers=headers,
        json={
            "portfolio_id": base_pid,
            "instrument_id": "NSE:SUNPHARMA",
            "side": "BUY",
            "quantity": 50,
        },
    )
    assert partial.status_code == 201
    assert partial.json()["execution_status"] == "PARTIAL_FILL"
    assert partial.json()["executed_quantity"] == 20

    # Sell partial holding of ITC
    ok_sell = client.post(
        "/api/v1/portfolios/trades",
        headers=headers,
        json={
            "portfolio_id": base_pid,
            "instrument_id": "NSE:ITC",
            "side": "SELL",
            "quantity": 100,
        },
    )
    assert ok_sell.status_code == 201
    assert ok_sell.json()["execution_status"] == "FILLED"


def test_reliability_anti_lookahead_and_signal_suspension(client) -> None:
    headers = register_and_auth(client, "rel@example.com")
    forecasts = []
    for ticker in ("NSE:TCS", "NSE:INFY", "NSE:HDFCBANK"):
        fct = client.post(
            f"/api/v1/forecasts/{ticker}/rerun",
            headers=headers,
            json={"forecast_horizon": "30D", "return_definition": "TOTAL_RETURN"},
        ).json()
        forecasts.append(fct)

    # Anti-lookahead check: realized_at before generated_at must fail
    past = (datetime.now(UTC) - timedelta(days=5)).isoformat()
    bad = client.post(
        "/api/v1/reliability/evaluate",
        headers=headers,
        json={
            "forecast_id": forecasts[0]["forecast_id"],
            "realized_price": 4200.0,
            "benchmark_return": 0.01,
            "realized_at": past,
        },
    )
    assert bad.status_code == 400

    # Record 3 severely wrong outcomes -> automatic signal suspension
    future = (datetime.now(UTC) + timedelta(days=30)).isoformat()
    for fct in forecasts:
        res = client.post(
            "/api/v1/reliability/evaluate",
            headers=headers,
            json={
                "forecast_id": fct["forecast_id"],
                "realized_price": fct["starting_price"] * 0.65,  # -35% crash vs positive forecast
                "benchmark_return": 0.02,
                "realized_at": future,
            },
        )
        assert res.status_code == 201

    rel = client.get("/api/v1/reliability").json()
    assert rel["signals_suspended"] is True
    assert rel["is_calibrated"] is False

    # New signal generated while suspended must be forced to WAIT
    new_fct = client.post(
        "/api/v1/forecasts/NSE:ITC/rerun",
        headers=headers,
        json={"forecast_horizon": "30D", "return_definition": "TOTAL_RETURN"},
    ).json()
    sigs = client.get("/api/v1/signals?instrument_id=NSE:ITC", headers=headers).json()
    matching = [s for s in sigs if s["forecast_id"] == new_fct["forecast_id"]]
    assert matching[0]["state"] == "WAIT"


def test_audit_tamper_detection_token_revocation_backup_and_openapi(
    client, db_session, test_db_path, tmp_path
) -> None:
    headers = register_and_auth(client, "sec@example.com")

    # Logout revokes JWT immediately
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401

    # Verify audit chain valid initially
    audit_resp = client.get("/api/v1/audit")
    assert audit_resp.status_code == 200
    assert audit_resp.json()["chain_valid"] is True

    # Tamper with an audit log entry -> verify_audit_chain detects tampering!
    first_log = db_session.query(AuditLog).order_by(AuditLog.sequence_no.asc()).first()
    assert first_log is not None
    first_log.action = "TAMPERED_ACTION"
    db_session.commit()
    valid_after, _ = verify_audit_chain(db_session)
    assert valid_after is False

    # Backup & restore SQLite verification
    bkp_file = backup_sqlite_database(test_db_path, tmp_path / "backups")
    assert bkp_file.exists()
    restored_path = tmp_path / "restored.sqlite3"
    assert restore_sqlite_database(bkp_file, restored_path) is True

    # Verify canonical docs/api/openapi.yaml matches app routes
    spec_path = Path("docs/api/openapi.yaml")
    assert spec_path.exists()
    with spec_path.open("r", encoding="utf-8") as f:
        doc_spec = yaml.safe_load(f)
    live_spec = fastapi_app.openapi()
    assert set(doc_spec["paths"].keys()) == set(live_spec["paths"].keys())
