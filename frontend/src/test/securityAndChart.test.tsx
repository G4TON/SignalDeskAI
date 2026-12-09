import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { PriceForecastChart } from "../components/PriceForecastChart";
import type { ForecastOut } from "../types/api";
import { sanitizeDisplayText, sanitizeSafeUrl } from "../utils/security";

const validForecast: ForecastOut = {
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
  calibration_notice: "Uncalibrated analytical estimate.",
  simple_explanation: "TCS forecast explanation.",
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
      day_offset: 15,
      date_label: "2026-12-24",
      lower_price: 4065.0,
      central_price: 4170.0,
      upper_price: 4275.0,
      downside_price: 4030.0,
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

describe("Security Helpers & PriceForecastChart", () => {
  it("blocks dangerous URLs and allows clean https URLs", () => {
    expect(sanitizeSafeUrl("javascript:alert(1)")).toBeNull();
    expect(sanitizeSafeUrl("data:text/html,<script>alert(1)</script>")).toBeNull();
    expect(sanitizeSafeUrl("https://user:pass@nseindia.com/doc")).toBeNull();
    expect(sanitizeSafeUrl("https://www.nseindia.com/filings")).toBe(
      "https://www.nseindia.com/filings",
    );
    expect(sanitizeDisplayText("Clean\u0000Text")).toBe("CleanText");
  });

  it("renders INR chart with historical anchor, forecast range, benchmark, and toggleable table", async () => {
    const user = userEvent.setup();
    render(<PriceForecastChart forecast={validForecast} />);

    expect(screen.getByText(/TCS — Reference Snapshot & 30D Projected Price Range/i)).toBeInTheDocument();
    expect(screen.getByText(/Benchmark: NIFTY 50/i)).toBeInTheDocument();
    expect(screen.getByText(/Historical Reference Snapshot/i)).toBeInTheDocument();
    expect(screen.getByText(/Downside Scenario/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /View Price Table/i }));
    expect(screen.getByText("2027-01-08")).toBeInTheDocument();
    expect(screen.getByText("₹4,219.40")).toBeInTheDocument();
  });

  it("handles null, empty, and invalid chart series cleanly without inventing data", () => {
    const { rerender } = render(<PriceForecastChart forecast={null} />);
    expect(screen.getByText(/Price & Forecast Chart Unavailable/i)).toBeInTheDocument();

    rerender(
      <PriceForecastChart
        forecast={{ ...validForecast, projected_series: [] }}
      />,
    );
    expect(screen.getByText(/Incomplete or Invalid Chart Data/i)).toBeInTheDocument();

    rerender(
      <PriceForecastChart
        forecast={{
          ...validForecast,
          projected_series: [
            {
              day_offset: 0,
              date_label: "2026-12-09",
              lower_price: 5000,
              central_price: 4000,
              upper_price: 3000, // invalid: lower > upper
              downside_price: 3500,
            },
            {
              day_offset: 30,
              date_label: "2027-01-08",
              lower_price: 4000,
              central_price: 4100,
              upper_price: 4200,
              downside_price: 3900,
            },
          ],
        }}
      />,
    );
    expect(screen.getByText(/Incomplete or Invalid Chart Data/i)).toBeInTheDocument();
  });
});
