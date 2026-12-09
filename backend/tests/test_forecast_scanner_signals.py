"""Tests for market data fields, 4-agent research, deterministic forecasts, scanner, and signals."""

from app.db.models import Instrument
from tests.conftest import register_and_auth


def test_market_data_preserves_19_fields_and_ticker_rename(client) -> None:
    resp = client.get("/api/v1/instruments/ZOMATO/market-data?use_fallback_only=true")
    assert resp.status_code == 200
    data = resp.json()
    required_fields = {
        "instrument_id",
        "company_id",
        "exchange",
        "ticker",
        "isin",
        "provider",
        "source_url",
        "event_time",
        "published_at",
        "updated_at",
        "fetched_at",
        "timestamp_utc",
        "currency",
        "raw_price",
        "adjusted_price",
        "adjustment_basis",
        "volume",
        "corporate_action_id",
        "source_version",
    }
    assert required_fields.issubset(data.keys())
    assert data["ticker"] == "ETERNAL"
    assert data["is_cached_fallback"] is True
    assert data["currency"] == "INR"

    # Fuzzy company name must NOT resolve
    assert client.get("/api/v1/instruments/Tata/market-data").status_code == 404


def test_price_return_vs_total_return_and_four_agents(client) -> None:
    r_price = client.post(
        "/api/v1/forecasts/NSE:ITC/rerun",
        json={"forecast_horizon": "30D", "return_definition": "PRICE_RETURN"},
    )
    r_total = client.post(
        "/api/v1/forecasts/NSE:ITC/rerun",
        json={"forecast_horizon": "30D", "return_definition": "TOTAL_RETURN"},
    )
    assert r_price.status_code == 201 and r_total.status_code == 201
    p_data = r_price.json()
    t_data = r_total.json()

    assert t_data["expected_return"] > p_data["expected_return"]
    roles = [m["authorized_role"] for m in t_data["agent_debate"]]
    assert set(roles) == {"BULL", "BEAR", "RISK", "JUDGE"}
    assert all(len(m["evidence_ids"]) >= 1 for m in t_data["agent_debate"])
    assert len(t_data["projected_series"]) >= 2


def test_baseline_scanner_and_no_reliable_opportunity(client, db_session) -> None:
    headers = register_and_auth(client, "scanner@example.com")
    scan = client.post(
        "/api/v1/scans",
        headers={**headers, "Idempotency-Key": "scan-001"},
        json={"forecast_horizon": "30D", "universe_filter": "ALL"},
    )
    assert scan.status_code == 201
    body = scan.json()
    assert body["outcome_status"] == "OPPORTUNITY_FOUND"
    assert body["winner"] is not None
    assert body["risk_adjusted_alternative"] is not None
    assert body["coverage"]["total_eligible"] >= 8
    assert body["coverage"]["analyzed_count"] >= 1

    # Idempotency returns identical scan_id
    scan_dup = client.post(
        "/api/v1/scans",
        headers={**headers, "Idempotency-Key": "scan-001"},
        json={"forecast_horizon": "30D", "universe_filter": "ALL"},
    )
    assert scan_dup.status_code == 201
    assert scan_dup.json()["scan_id"] == body["scan_id"]

    # Displaying a BUY signal must NEVER auto-create a simulated trade
    portfolios = client.get("/api/v1/portfolios", headers=headers).json()
    trades = client.get(
        f"/api/v1/portfolios/{portfolios[0]['portfolio_id']}/trades", headers=headers
    ).json()
    assert trades == []

    # Suspend all instruments -> scanner returns NO_RELIABLE_OPPORTUNITY rather than fabricating a winner
    for inst in db_session.query(Instrument).all():
        inst.status = "SUSPENDED"
    db_session.commit()

    empty_scan = client.post(
        "/api/v1/scans",
        headers=headers,
        json={"forecast_horizon": "30D", "universe_filter": "ALL"},
    )
    assert empty_scan.status_code == 201
    assert empty_scan.json()["outcome_status"] == "NO_RELIABLE_OPPORTUNITY"
    assert empty_scan.json()["winner"] is None


def test_signal_state_machine_transitions(client) -> None:
    client.post(
        "/api/v1/forecasts/NSE:INFY/rerun",
        json={"forecast_horizon": "30D", "return_definition": "TOTAL_RETURN"},
    )
    signals = client.get("/api/v1/signals?instrument_id=NSE:INFY").json()
    assert len(signals) >= 1
    sig = signals[0]
    sig_id = sig["signal_id"]

    # Valid transition to RECHECK_REQUIRED
    ok = client.post(
        f"/api/v1/signals/{sig_id}/transition",
        json={"target_state": "RECHECK_REQUIRED", "reason": "New earnings filing arrived."},
    )
    assert ok.status_code == 200
    assert ok.json()["state"] == "RECHECK_REQUIRED"

    # Invalid transition from RECHECK_REQUIRED directly to CLOSED
    bad = client.post(
        f"/api/v1/signals/{sig_id}/transition",
        json={"target_state": "CLOSED", "reason": "Invalid skip"},
    )
    assert bad.status_code == 400
