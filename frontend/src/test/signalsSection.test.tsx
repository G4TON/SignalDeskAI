import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { api } from "../api/endpoints";
import { SectionSignals } from "../components/SectionSignals";
import type {
  ForecastOut,
  InstrumentOut,
  MarketDataRecordOut,
  SignalOut,
} from "../types/api";

const instruments: InstrumentOut[] = [
  {
    instrument_id: "NSE:TCS",
    company_id: "COMP_TCS",
    exchange: "NSE",
    ticker: "TCS",
    isin: "INE467B01029",
    company_name: "Tata Consultancy Services Limited",
    sector: "Information Technology",
    status: "ACTIVE",
    previous_tickers: [],
    delisted_at: null,
  },
];

const sampleSignal: SignalOut = {
  signal_id: "sig-1",
  instrument_id: "NSE:TCS",
  ticker: "TCS",
  forecast_id: "fct-1",
  run_scope: "BASELINE",
  scenario_id: null,
  state: "BUY_CONDITION_MET",
  entry_conditions: "Enter only within ₹4,058.69–₹4,161.71 during open market session.",
  eligible_entry_min: 4058.69,
  eligible_entry_max: 4161.71,
  profit_target: 4338.89,
  risk_threshold: 3992.76,
  thesis_invalidation: "Invalidate thesis if price closes below ₹3,992.76.",
  forecast_expiry: "2026-12-23T10:00:00Z",
  estimated_quantity: 24,
  estimated_gross_return: 0.028,
  estimated_net_return: 0.024,
  recheck_reason: null,
  updated_at: "2026-12-09T10:00:00Z",
};

const sampleForecast: ForecastOut = {
  forecast_id: "fct-1",
  run_scope: "BASELINE",
  baseline_forecast_id: null,
  scenario_id: null,
  instrument_id: "NSE:TCS",
  ticker: "TCS",
  starting_price: 4120.5,
  price_timestamp: "2026-12-09T10:00:00Z",
  return_definition: "TOTAL_RETURN",
  forecast_horizon: "30D",
  benchmark: "NIFTY 50",
  expected_return: 0.024,
  lower_estimate: -0.018,
  central_estimate: 0.024,
  upper_estimate: 0.066,
  downside_estimate: -0.031,
  forecast_uncertainty: 0.032,
  probability_positive: 0.71,
  transaction_cost_assumptions: { total_round_trip_cost_pct: 0.0042 },
  evidence_ids: ["ev-1"],
  market_snapshot_id: "snap-1",
  model_version: "signaldesk-model-v1.0.0",
  formula_version: "deterministic-formula-v1.0.0",
  generated_at: "2026-12-09T10:01:00Z",
  calibration_notice: "Uncalibrated analytical intervals.",
  simple_explanation: "TCS deterministic forecast.",
  projected_series: [
    {
      day_offset: 0,
      date_label: "2026-12-09",
      lower_price: 4120.5,
      central_price: 4120.5,
      upper_price: 4120.5,
      downside_price: 4120.5,
    },
    {
      day_offset: 30,
      date_label: "2027-01-08",
      lower_price: 4046.3,
      central_price: 4219.4,
      upper_price: 4392.4,
      downside_price: 3992.8,
    },
  ],
  agent_debate: [],
};

const fallbackMarketData: MarketDataRecordOut = {
  snapshot_id: "snap-1",
  instrument_id: "NSE:TCS",
  company_id: "COMP_TCS",
  exchange: "NSE",
  ticker: "TCS",
  isin: "INE467B01029",
  provider: "snapshot_fallback",
  source_url: "https://www.nseindia.com",
  event_time: "2026-12-09T10:00:00Z",
  published_at: "2026-12-09T10:00:00Z",
  updated_at: "2026-12-09T10:00:00Z",
  fetched_at: "2026-12-09T10:00:00Z",
  timestamp_utc: "2026-12-09T10:00:00Z",
  currency: "INR",
  raw_price: 4120.5,
  adjusted_price: 4120.5,
  adjustment_basis: "SPLIT_AND_DIVIDEND_ADJUSTED",
  volume: 2450000,
  corporate_action_id: null,
  source_version: "v1",
  is_cached_fallback: true,
  market_session_status: "OPEN",
  is_halted: false,
  circuit_limit_hit: false,
  data_freshness_seconds: 120,
  avg_daily_volume_20d: 2300000,
  volatility_annualized: 0.19,
};

describe("SectionSignals (Section B)", () => {
  it("renders signal details, fallback warning, and never auto-submits paper trades on BUY_CONDITION_MET", async () => {
    vi.spyOn(api, "listSignals").mockResolvedValue([sampleSignal]);
    vi.spyOn(api, "getForecast").mockResolvedValue(sampleForecast);
    vi.spyOn(api, "getMarketData").mockResolvedValue(fallbackMarketData);
    const tradeSpy = vi.spyOn(api, "submitPaperTrade");

    render(
      <SectionSignals
        instruments={instruments}
        selectedInstrumentId="NSE:TCS"
        onSelectInstrument={vi.fn()}
        onInspectEvidence={vi.fn()}
        user={null}
        onOpenAuth={vi.fn()}
        reliability={null}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText(/Tata Consultancy Services Limited \(TCS\)/i)).toBeInTheDocument();
    });

    expect(screen.getAllByText("BUY_CONDITION_MET").length).toBeGreaterThanOrEqual(1);
    expect(await screen.findByText(/Cached Snapshot Fallback:/i)).toBeInTheDocument();
    expect(screen.getByText(/24 shares/i)).toBeInTheDocument();
    expect(screen.getByText(/0.42%/i)).toBeInTheDocument();
    expect(tradeSpy).not.toHaveBeenCalled();
  });

  it("executes valid signal state transitions via backend", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "listSignals").mockResolvedValue([sampleSignal]);
    vi.spyOn(api, "getForecast").mockResolvedValue(sampleForecast);
    vi.spyOn(api, "getMarketData").mockResolvedValue(fallbackMarketData);
    const transSpy = vi.spyOn(api, "transitionSignal").mockResolvedValue({
      ...sampleSignal,
      state: "HOLD",
      updated_at: "2026-12-09T10:05:00Z",
    });

    render(
      <SectionSignals
        instruments={instruments}
        selectedInstrumentId="NSE:TCS"
        onSelectInstrument={vi.fn()}
        onInspectEvidence={vi.fn()}
        user={null}
        onOpenAuth={vi.fn()}
        reliability={null}
      />,
    );

    await waitFor(() => {
      expect(screen.getByLabelText(/Target State/i)).toBeInTheDocument();
    });

    await user.selectOptions(screen.getByLabelText(/Target State/i), "HOLD");
    await user.type(screen.getByLabelText(/Transition Reason/i), "Simulated position entered.");
    await user.click(screen.getByRole("button", { name: /Apply State Transition/i }));

    await waitFor(() => {
      expect(transSpy).toHaveBeenCalledWith("sig-1", {
        target_state: "HOLD",
        reason: "Simulated position entered.",
      });
    });
  });
});
