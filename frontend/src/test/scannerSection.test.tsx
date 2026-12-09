import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { api } from "../api/endpoints";
import { SectionScanner } from "../components/SectionScanner";
import type { ForecastOut, InstrumentOut, ScanResultOut } from "../types/api";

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

const completedScan: ScanResultOut = {
  scan_id: "scan-1",
  job_id: "job-1",
  status: "COMPLETED",
  outcome_status: "OPPORTUNITY_FOUND",
  forecast_horizon: "30D",
  winner: {
    instrument_id: "NSE:INFY",
    ticker: "INFY",
    company_name: "Infosys Limited",
    sector: "Information Technology",
    forecast_id: "fct-infy",
    expected_net_return: 0.0285,
    downside_estimate: -0.032,
    risk_adjusted_score: 0.89,
    excluded: false,
    exclusion_reason: null,
  },
  risk_adjusted_alternative: {
    instrument_id: "NSE:ICICIBANK",
    ticker: "ICICIBANK",
    company_name: "ICICI Bank Limited",
    sector: "Banking & Financial Services",
    forecast_id: "fct-icici",
    expected_net_return: 0.024,
    downside_estimate: -0.022,
    risk_adjusted_score: 1.09,
    excluded: false,
    exclusion_reason: null,
  },
  candidates: [
    {
      instrument_id: "NSE:INFY",
      ticker: "INFY",
      company_name: "Infosys Limited",
      sector: "Information Technology",
      forecast_id: "fct-infy",
      expected_net_return: 0.0285,
      downside_estimate: -0.032,
      risk_adjusted_score: 0.89,
      excluded: false,
      exclusion_reason: null,
    },
    {
      instrument_id: "NSE:ILLIQ",
      ticker: "ILLIQ",
      company_name: "Illiquid Sample Ltd",
      sector: "Other",
      forecast_id: null,
      expected_net_return: null,
      downside_estimate: null,
      risk_adjusted_score: null,
      excluded: true,
      exclusion_reason: "INSUFFICIENT_LIQUIDITY",
    },
  ],
  coverage: {
    scan_id: "scan-1",
    total_eligible: 9,
    scanned_count: 9,
    analyzed_count: 8,
    excluded_count: 1,
    exclusion_reasons: { INSUFFICIENT_LIQUIDITY: 1 },
    data_timestamps: { INFY: "2026-12-09T10:00:00Z" },
    forecast_horizon: "30D",
    ranking_criteria: "Baseline-only verified claims with 10% selection-bias shrinkage.",
    risk_summary: "Evaluated 8/9 instruments; excluded 1 for liquidity.",
  },
  started_at: "2026-12-09T10:00:00Z",
  completed_at: "2026-12-09T10:00:04Z",
};

const sampleForecast: ForecastOut = {
  forecast_id: "fct-infy",
  run_scope: "BASELINE",
  baseline_forecast_id: null,
  scenario_id: null,
  instrument_id: "NSE:INFY",
  ticker: "INFY",
  starting_price: 1865.25,
  price_timestamp: "2026-12-09T10:00:00Z",
  return_definition: "TOTAL_RETURN",
  forecast_horizon: "30D",
  benchmark: "NIFTY 50",
  expected_return: 0.031,
  lower_estimate: -0.015,
  central_estimate: 0.031,
  upper_estimate: 0.077,
  downside_estimate: -0.032,
  forecast_uncertainty: 0.035,
  probability_positive: 0.74,
  transaction_cost_assumptions: { total_round_trip_cost_pct: 0.004 },
  evidence_ids: ["ev-1", "ev-2"],
  market_snapshot_id: "snap-infy",
  model_version: "signaldesk-model-v1.0.0",
  formula_version: "deterministic-formula-v1.0.0",
  generated_at: "2026-12-09T10:00:02Z",
  calibration_notice: "Uncalibrated analytical intervals.",
  simple_explanation: "Infosys verified guidance supports positive drift.",
  projected_series: [],
  agent_debate: [
    {
      message_id: "m-risk",
      agent_identity: "risk-agent",
      authorized_role: "RISK",
      timestamp_utc: "2026-12-09T10:00:01Z",
      schema_version: "1.0",
      evidence_ids: ["ev-1"],
      summary: "Monitor FX volatility.",
      key_points: ["FX exposure"],
      risk_flags: ["USD/INR currency swing risk"],
    },
  ],
};

describe("SectionScanner (Section A)", () => {
  it("runs one-click scan, shows coverage, exclusions, winner, and risk-adjusted alternative", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "listScans").mockResolvedValue([]);
    vi.spyOn(api, "startScan").mockResolvedValue(completedScan);
    vi.spyOn(api, "getScanCoverage").mockResolvedValue(completedScan.coverage);
    vi.spyOn(api, "getForecast").mockImplementation(async (fctId: string) =>
      fctId === "fct-icici"
        ? {
            ...sampleForecast,
            forecast_id: "fct-icici",
            instrument_id: "NSE:ICICIBANK",
            ticker: "ICICIBANK",
            evidence_ids: ["ev-3"],
            agent_debate: [],
          }
        : sampleForecast,
    );

    render(
      <SectionScanner
        instruments={instruments}
        onInspectSignals={vi.fn()}
        onInspectEvidence={vi.fn()}
      />,
    );

    const btn = await screen.findByRole("button", { name: /FIND BEST OPPORTUNITY/i });
    await user.click(btn);

    await waitFor(() => {
      expect(screen.getByText("Infosys Limited (INFY)")).toBeInTheDocument();
    });
    expect(screen.getByText("ICICI Bank Limited (ICICIBANK)")).toBeInTheDocument();
    expect(screen.getByText("INSUFFICIENT_LIQUIDITY: 1")).toBeInTheDocument();
    expect(screen.getByText("USD/INR currency swing risk")).toBeInTheDocument();
    expect(screen.getByText(/2 verified source\(s\)/i)).toBeInTheDocument();
  });

  it("displays NO_RELIABLE_OPPORTUNITY honestly without inventing a winner", async () => {
    const emptyScan: ScanResultOut = {
      ...completedScan,
      outcome_status: "NO_RELIABLE_OPPORTUNITY",
      winner: null,
      risk_adjusted_alternative: null,
    };
    vi.spyOn(api, "listScans").mockResolvedValue([emptyScan]);
    vi.spyOn(api, "getScanCoverage").mockResolvedValue(emptyScan.coverage);

    render(
      <SectionScanner
        instruments={instruments}
        onInspectSignals={vi.fn()}
        onInspectEvidence={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(
        screen.getByText(/No stock in the scanned universe met the verified evidence/i),
      ).toBeInTheDocument();
    });
    expect(screen.queryByText(/Highest Model-Estimated Return/i)).not.toBeInTheDocument();
  });

  it("clearly flags incomplete/failed scans", async () => {
    const failedScan: ScanResultOut = {
      ...completedScan,
      status: "FAILED",
      outcome_status: "FAILED",
      winner: null,
      risk_adjusted_alternative: null,
      completed_at: null,
    };
    vi.spyOn(api, "listScans").mockResolvedValue([failedScan]);
    vi.spyOn(api, "getScanCoverage").mockResolvedValue(failedScan.coverage);

    render(
      <SectionScanner
        instruments={instruments}
        onInspectSignals={vi.fn()}
        onInspectEvidence={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText(/Incomplete Scan \(FAILED\)/i)).toBeInTheDocument();
    });
  });
});
