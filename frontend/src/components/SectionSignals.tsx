import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  ArrowRight,
  RefreshCw,
  ShieldAlert,
  Wallet,
} from "lucide-react";
import { ApiError } from "../api/client";
import { api } from "../api/endpoints";
import type {
  ForecastOut,
  InstrumentOut,
  MarketDataRecordOut,
  ModelReliabilityResponse,
  PaperPortfolioOut,
  PaperTradeOut,
  ReturnDefinition,
  RunScope,
  SignalOut,
  SignalState,
  TradeSide,
  UserPublic,
} from "../types/api";
import {
  formatFreshness,
  formatInr,
  formatInteger,
  formatPct,
  formatSignedPct,
  formatTimestampIst,
  isTimestampExpired,
} from "../utils/format";
import { sanitizeDisplayText } from "../utils/security";
import { EmptyStatePanel, ErrorBanner, LoadingPanel } from "./EmptyErrorState";
import { PriceForecastChart } from "./PriceForecastChart";
import { RunScopeBadge, SignalStateBadge } from "./StatusBadges";

interface SectionSignalsProps {
  instruments: InstrumentOut[];
  selectedInstrumentId: string;
  onSelectInstrument: (instrumentId: string) => void;
  onInspectEvidence: (instrumentId: string) => void;
  user: UserPublic | null;
  onOpenAuth: () => void;
  reliability: ModelReliabilityResponse | null;
}

const ALLOWED_TRANSITIONS: Record<SignalState, SignalState[]> = {
  NO_SIGNAL: ["WATCH", "BUY_CONDITION_MET", "WAIT"],
  WATCH: ["BUY_CONDITION_MET", "WAIT", "RECHECK_REQUIRED", "EXPIRED", "NO_SIGNAL"],
  BUY_CONDITION_MET: [
    "HOLD",
    "WAIT",
    "RECHECK_REQUIRED",
    "EXPIRED",
    "EXIT_CONDITION_MET",
  ],
  HOLD: ["EXIT_CONDITION_MET", "RECHECK_REQUIRED", "EXPIRED", "CLOSED"],
  EXIT_CONDITION_MET: ["CLOSED", "RECHECK_REQUIRED", "EXPIRED"],
  WAIT: ["WATCH", "BUY_CONDITION_MET", "RECHECK_REQUIRED", "EXPIRED", "NO_SIGNAL"],
  RECHECK_REQUIRED: [
    "WATCH",
    "BUY_CONDITION_MET",
    "HOLD",
    "WAIT",
    "EXPIRED",
    "NO_SIGNAL",
  ],
  EXPIRED: ["RECHECK_REQUIRED", "CLOSED"],
  CLOSED: [],
};

const PLAIN_STATE_HINT: Record<SignalState, string> = {
  BUY_CONDITION_MET: "Entry conditions met — review before simulating a paper buy.",
  HOLD: "Hold simulated position until target or stop threshold.",
  WATCH: "Positive setup — waiting for stronger confirmation.",
  EXIT_CONDITION_MET: "Exit trigger reached — consider closing paper position.",
  WAIT: "Paused due to market halt, circuit, or model reliability guard.",
  RECHECK_REQUIRED: "Price or evidence shifted — re-run analysis to verify.",
  EXPIRED: "Forecast window ended — run a fresh analysis.",
  CLOSED: "Position cycle closed.",
  NO_SIGNAL: "No actionable setup right now.",
};

export function SectionSignals({
  instruments,
  selectedInstrumentId,
  onSelectInstrument,
  onInspectEvidence,
  user,
  onOpenAuth,
  reliability,
}: SectionSignalsProps) {
  const [scopeFilter, setScopeFilter] = useState<"ALL" | RunScope>("ALL");
  const [instrumentFilter, setInstrumentFilter] = useState<string>("ALL");

  const [signals, setSignals] = useState<SignalOut[]>([]);
  const [selectedSignalId, setSelectedSignalId] = useState<string | null>(null);
  const [loadingSignals, setLoadingSignals] = useState(true);
  const [signalsError, setSignalsError] = useState<string | null>(null);

  const [forecast, setForecast] = useState<ForecastOut | null>(null);
  const [marketData, setMarketData] = useState<MarketDataRecordOut | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const [rerunHorizon, setRerunHorizon] = useState<"7D" | "30D" | "90D">("30D");
  const [rerunDef, setRerunDef] = useState<ReturnDefinition>("TOTAL_RETURN");
  const [rerunning, setRerunning] = useState(false);
  const [rerunError, setRerunError] = useState<string | null>(null);

  const [targetState, setTargetState] = useState<SignalState>("WATCH");
  const [transitionReason, setTransitionReason] = useState("");
  const [transitioning, setTransitioning] = useState(false);
  const [transitionError, setTransitionError] = useState<string | null>(null);

  const [portfolios, setPortfolios] = useState<PaperPortfolioOut[]>([]);
  const [selectedPortfolioId, setSelectedPortfolioId] = useState<string>("");
  const [trades, setTrades] = useState<PaperTradeOut[]>([]);
  const [tradeSide, setTradeSide] = useState<TradeSide>("BUY");
  const [tradeQty, setTradeQty] = useState<string>("10");
  const [orderType, setOrderType] = useState<"MARKET" | "LIMIT">("MARKET");
  const [limitPrice, setLimitPrice] = useState<string>("");
  const [submittingTrade, setSubmittingTrade] = useState(false);
  const [tradeMessage, setTradeMessage] = useState<{
    kind: "info" | "error";
    text: string;
  } | null>(null);

  const fetchSignals = useCallback(async () => {
    setLoadingSignals(true);
    setSignalsError(null);
    try {
      const list = await api.listSignals({
        run_scope: scopeFilter === "ALL" ? undefined : scopeFilter,
        instrument_id: instrumentFilter === "ALL" ? undefined : instrumentFilter,
      });
      setSignals(list);
      setSelectedSignalId((prev) => {
        if (prev && list.some((s) => s.signal_id === prev)) return prev;
        if (selectedInstrumentId) {
          const match = list.find((s) => s.instrument_id === selectedInstrumentId);
          if (match) return match.signal_id;
        }
        return list[0]?.signal_id ?? null;
      });
    } catch (err) {
      setSignalsError(
        err instanceof ApiError ? err.message : "Unable to fetch signals from backend.",
      );
    } finally {
      setLoadingSignals(false);
    }
  }, [scopeFilter, instrumentFilter, selectedInstrumentId]);

  useEffect(() => {
    void fetchSignals();
  }, [fetchSignals]);

  const selectedSignal = useMemo(
    () => signals.find((s) => s.signal_id === selectedSignalId) ?? null,
    [signals, selectedSignalId],
  );

  const selectedInstrument = useMemo(() => {
    const id = selectedSignal?.instrument_id ?? selectedInstrumentId;
    return instruments.find((i) => i.instrument_id === id) ?? null;
  }, [instruments, selectedSignal, selectedInstrumentId]);

  useEffect(() => {
    if (!selectedSignal) {
      setForecast(null);
      setMarketData(null);
      return;
    }
    const nextTargets = ALLOWED_TRANSITIONS[selectedSignal.state];
    if (nextTargets[0]) {
      setTargetState(nextTargets[0]);
    }
    setTradeQty(String(Math.max(1, selectedSignal.estimated_quantity)));

    let cancelled = false;
    setDetailLoading(true);
    setDetailError(null);

    Promise.all([
      api.getForecast(selectedSignal.forecast_id),
      api.getMarketData(selectedSignal.instrument_id),
    ])
      .then(([fct, md]) => {
        if (cancelled) return;
        setForecast(fct);
        setMarketData(md);
      })
      .catch((err) => {
        if (cancelled) return;
        setDetailError(
          err instanceof ApiError
            ? err.message
            : "Failed to load forecast and market snapshot details.",
        );
      })
      .finally(() => {
        if (!cancelled) setDetailLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [selectedSignal]);

  const loadPortfolios = useCallback(async () => {
    if (!user) {
      setPortfolios([]);
      setSelectedPortfolioId("");
      setTrades([]);
      return;
    }
    try {
      const list = await api.listPortfolios();
      setPortfolios(list);
      const preferred =
        list.find(
          (p) =>
            selectedSignal &&
            p.run_scope === selectedSignal.run_scope &&
            (selectedSignal.run_scope === "BASELINE" ||
              p.scenario_id === selectedSignal.scenario_id),
        ) ?? list[0];
      if (preferred) {
        setSelectedPortfolioId(preferred.portfolio_id);
        const t = await api.listPortfolioTrades(preferred.portfolio_id);
        setTrades(t);
      }
    } catch {
      // Keep UI usable
    }
  }, [user, selectedSignal]);

  useEffect(() => {
    void loadPortfolios();
  }, [loadPortfolios]);

  async function handleSelectPortfolio(pid: string) {
    setSelectedPortfolioId(pid);
    try {
      const t = await api.listPortfolioTrades(pid);
      setTrades(t);
    } catch {
      setTrades([]);
    }
  }

  async function handleRerunAnalysis() {
    const instId = selectedSignal?.instrument_id ?? selectedInstrumentId;
    if (!instId) return;
    setRerunning(true);
    setRerunError(null);
    try {
      await api.rerunForecast(instId, {
        forecast_horizon: rerunHorizon,
        return_definition: rerunDef,
      });
      await fetchSignals();
    } catch (err) {
      setRerunError(err instanceof ApiError ? err.message : "Failed to rerun analysis.");
    } finally {
      setRerunning(false);
    }
  }

  async function handleSignalTransition(e: FormEvent) {
    e.preventDefault();
    if (!selectedSignal) return;
    setTransitioning(true);
    setTransitionError(null);
    try {
      const updated = await api.transitionSignal(selectedSignal.signal_id, {
        target_state: targetState,
        reason: transitionReason.trim(),
      });
      setSignals((prev) =>
        prev.map((s) => (s.signal_id === updated.signal_id ? updated : s)),
      );
      setTransitionReason("");
    } catch (err) {
      setTransitionError(
        err instanceof ApiError ? err.message : "Signal state transition rejected.",
      );
    } finally {
      setTransitioning(false);
    }
  }

  async function handleSubmitPaperTrade(e: FormEvent) {
    e.preventDefault();
    if (!selectedPortfolioId || !selectedSignal) return;
    setSubmittingTrade(true);
    setTradeMessage(null);
    try {
      const qty = Number.parseInt(tradeQty, 10);
      const parsedLimit =
        orderType === "LIMIT" && limitPrice.trim() ? Number.parseFloat(limitPrice) : null;
      const trade = await api.submitPaperTrade({
        portfolio_id: selectedPortfolioId,
        instrument_id: selectedSignal.instrument_id,
        side: tradeSide,
        quantity: qty,
        order_type: orderType,
        limit_price: parsedLimit,
        signal_id: selectedSignal.signal_id,
      });
      setTradeMessage({
        kind: trade.execution_status === "REJECTED" ? "error" : "info",
        text:
          trade.execution_status === "REJECTED"
            ? `Rejected: ${trade.rejection_reason ?? "Risk limit exceeded."}`
            : `${trade.execution_status}: ${trade.side} ${trade.executed_quantity}/${trade.requested_quantity} ${trade.ticker} @ ${formatInr(trade.execution_price)} (Fees: ${formatInr(trade.estimated_fees_and_taxes)})`,
      });
      await loadPortfolios();
    } catch (err) {
      setTradeMessage({
        kind: "error",
        text: err instanceof ApiError ? err.message : "Paper trade failed.",
      });
    } finally {
      setSubmittingTrade(false);
    }
  }

  const activePortfolio =
    portfolios.find((p) => p.portfolio_id === selectedPortfolioId) ?? portfolios[0] ?? null;

  const finalPoint =
    forecast && forecast.projected_series.length > 0
      ? forecast.projected_series[forecast.projected_series.length - 1] ?? null
      : null;

  const totalCostPct = forecast?.transaction_cost_assumptions?.total_round_trip_cost_pct ?? null;
  const signalExpired = selectedSignal ? isTimestampExpired(selectedSignal.forecast_expiry) : false;

  return (
    <section className="stack-md" aria-labelledby="signals-heading">
      {reliability?.signals_suspended ? (
        <div className="banner banner-warning" role="alert">
          <ShieldAlert size={18} className="text-warning" aria-hidden="true" />
          <div>
            <strong>Signals Paused (Reliability Guard)</strong>
            <div className="small">
              {sanitizeDisplayText(
                reliability.suspension_reason ?? "Signals are held in WAIT.",
              )}
            </div>
          </div>
        </div>
      ) : null}

      {/* Compact Filter & Analyze Bar */}
      <div className="panel stack-sm">
        <div className="split-row">
          <div>
            <h2 id="signals-heading" className="section-title">
              Buy / Sell Signals
            </h2>
            <p className="small muted" style={{ margin: "2px 0 0" }}>
              Clear entry, target, stop-loss, and paper-trade sizing. Never auto-buys.
            </p>
          </div>
          <button type="button" className="btn btn-sm" onClick={() => void fetchSignals()}>
            <RefreshCw size={13} aria-hidden="true" />
            Refresh
          </button>
        </div>

        <div className="inline-form">
          <div className="field" style={{ minWidth: 160 }}>
            <label htmlFor="sig-scope-filter">Scope</label>
            <select
              id="sig-scope-filter"
              className="select"
              value={scopeFilter}
              onChange={(e) => setScopeFilter(e.target.value as "ALL" | RunScope)}
            >
              <option value="ALL">All Scopes</option>
              <option value="BASELINE">BASELINE (Verified)</option>
              <option value="SCENARIO">SCENARIO (What-If)</option>
            </select>
          </div>

          <div className="field" style={{ minWidth: 210 }}>
            <label htmlFor="sig-inst-filter">Stock</label>
            <select
              id="sig-inst-filter"
              className="select"
              value={instrumentFilter}
              onChange={(e) => {
                setInstrumentFilter(e.target.value);
                if (e.target.value !== "ALL") onSelectInstrument(e.target.value);
              }}
            >
              <option value="ALL">All Stocks</option>
              {instruments.map((inst) => (
                <option key={inst.instrument_id} value={inst.instrument_id}>
                  {inst.ticker} — {inst.company_name}
                </option>
              ))}
            </select>
          </div>

          <div className="field" style={{ minWidth: 110 }}>
            <label htmlFor="rerun-horizon">Horizon</label>
            <select
              id="rerun-horizon"
              className="select"
              value={rerunHorizon}
              onChange={(e) => setRerunHorizon(e.target.value as "7D" | "30D" | "90D")}
            >
              <option value="7D">7D</option>
              <option value="30D">30D</option>
              <option value="90D">90D</option>
            </select>
          </div>

          <div className="field" style={{ minWidth: 145 }}>
            <label htmlFor="rerun-def">Return Type</label>
            <select
              id="rerun-def"
              className="select"
              value={rerunDef}
              onChange={(e) => setRerunDef(e.target.value as ReturnDefinition)}
            >
              <option value="TOTAL_RETURN">TOTAL_RETURN</option>
              <option value="PRICE_RETURN">PRICE_RETURN</option>
            </select>
          </div>

          <button
            type="button"
            className="btn btn-primary"
            disabled={rerunning || !(selectedSignal?.instrument_id ?? selectedInstrumentId)}
            onClick={() => void handleRerunAnalysis()}
          >
            {rerunning
              ? "Analyzing..."
              : `Analyze ${selectedSignal?.ticker ?? selectedInstrument?.ticker ?? "Stock"}`}
          </button>
        </div>

        {rerunError ? <ErrorBanner title="Analysis Failed" message={rerunError} /> : null}
      </div>

      {signalsError ? (
        <ErrorBanner title="Signals Unavailable" message={signalsError} onRetry={fetchSignals} />
      ) : null}

      {loadingSignals ? (
        <LoadingPanel label="Loading signals..." />
      ) : signals.length === 0 ? (
        <EmptyStatePanel
          title="No signals yet"
          description="Click Analyze above or run Find Best Opportunity to generate signals."
        />
      ) : (
        <div className="stack-md">
          {/* Clean Signal Pills / Compact Table */}
          <div className="panel stack-sm">
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Stock</th>
                    <th>Scope</th>
                    <th>Signal</th>
                    <th>Entry Band</th>
                    <th>Target</th>
                    <th>Stop / Risk</th>
                    <th>Net Return</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {signals.map((sig) => {
                    const isSelected = sig.signal_id === selectedSignal?.signal_id;
                    return (
                      <tr
                        key={sig.signal_id}
                        style={
                          isSelected ? { background: "rgba(56, 189, 248, 0.08)" } : undefined
                        }
                      >
                        <td className="mono">
                          <strong>{sig.ticker}</strong>
                        </td>
                        <td>
                          <RunScopeBadge scope={sig.run_scope} />
                        </td>
                        <td>
                          <SignalStateBadge state={sig.state} />
                        </td>
                        <td className="mono small">
                          {formatInr(sig.eligible_entry_min)} – {formatInr(sig.eligible_entry_max)}
                        </td>
                        <td className="mono text-positive">{formatInr(sig.profit_target)}</td>
                        <td className="mono text-negative">{formatInr(sig.risk_threshold)}</td>
                        <td
                          className={`mono ${sig.estimated_net_return >= 0 ? "text-positive" : "text-negative"}`}
                        >
                          {formatSignedPct(sig.estimated_net_return)}
                        </td>
                        <td>
                          <button
                            type="button"
                            className={`btn btn-sm ${isSelected ? "btn-primary" : ""}`}
                            onClick={() => setSelectedSignalId(sig.signal_id)}
                          >
                            {isSelected ? "Selected" : "View"}
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {selectedSignal ? (
            <div className="stack-md">
              {selectedSignal.run_scope === "SCENARIO" ? (
                <div className="banner banner-scenario small" role="status">
                  <AlertTriangle size={16} className="text-scenario" aria-hidden="true" />
                  <span>
                    <strong>What-If Scenario Signal:</strong> Based on user assumptions/shocks, not
                    verified baseline market data.
                  </span>
                </div>
              ) : null}

              {signalExpired || selectedSignal.state === "EXPIRED" ? (
                <div className="banner banner-warning small" role="status">
                  <AlertTriangle size={16} className="text-warning" aria-hidden="true" />
                  <span>
                    <strong>Expired Signal:</strong> Valid until{" "}
                    {formatTimestampIst(selectedSignal.forecast_expiry)}. Click Analyze to refresh.
                  </span>
                </div>
              ) : null}

              {selectedSignal.recheck_reason ? (
                <div className="banner banner-warning small" role="status">
                  <AlertTriangle size={16} className="text-warning" aria-hidden="true" />
                  <span>{sanitizeDisplayText(selectedSignal.recheck_reason)}</span>
                </div>
              ) : null}

              {detailError ? (
                <ErrorBanner title="Market Data / Forecast Error" message={detailError} />
              ) : null}

              {/* At-a-Glance Summary Card */}
              <div className="panel stack-md">
                <div className="split-row">
                  <div>
                    <div className="row-wrap">
                      <h3 className="section-title">
                        {selectedInstrument
                          ? `${sanitizeDisplayText(selectedInstrument.company_name)} (${selectedSignal.ticker})`
                          : selectedSignal.ticker}
                      </h3>
                      <SignalStateBadge state={selectedSignal.state} />
                      <RunScopeBadge scope={selectedSignal.run_scope} />
                    </div>
                    <div className="small muted" style={{ marginTop: 4 }}>
                      {PLAIN_STATE_HINT[selectedSignal.state]}{" "}
                      <span className="mono">
                        ({selectedSignal.instrument_id} ·{" "}
                        {marketData?.exchange ?? selectedInstrument?.exchange ?? "NSE"} · ISIN{" "}
                        {marketData?.isin ?? selectedInstrument?.isin ?? "—"})
                      </span>
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => onInspectEvidence(selectedSignal.instrument_id)}
                  >
                    See Evidence <ArrowRight size={13} aria-hidden="true" />
                  </button>
                </div>

                {marketData?.is_cached_fallback ? (
                  <div className="banner banner-warning small" role="status">
                    <AlertTriangle size={15} className="text-warning" aria-hidden="true" />
                    <span>
                      <strong>Cached Snapshot Fallback:</strong> Shown price is from{" "}
                      {marketData.provider} ({formatFreshness(marketData.data_freshness_seconds)}),
                      not live exchange streaming.
                    </span>
                  </div>
                ) : null}

                {(marketData?.is_halted || marketData?.circuit_limit_hit) ? (
                  <div className="banner banner-danger small" role="alert">
                    <ShieldAlert size={15} className="text-negative" aria-hidden="true" />
                    <span>Trading halt or circuit limit active on {selectedSignal.ticker}.</span>
                  </div>
                ) : null}

                {/* Key Visual KPI Strip */}
                <div className="hero-strip">
                  <div className="kpi-card">
                    <div className="kpi-label">Latest Price</div>
                    <div className="kpi-value mono">
                      {marketData
                        ? formatInr(marketData.raw_price)
                        : forecast
                          ? formatInr(forecast.starting_price)
                          : "—"}
                    </div>
                    <div className="kpi-sub">
                      {marketData ? marketData.market_session_status : "Snapshot"} ·{" "}
                      {formatTimestampIst(marketData?.event_time ?? forecast?.price_timestamp)}
                    </div>
                  </div>

                  <div className="kpi-card">
                    <div className="kpi-label">Buy Zone</div>
                    <div className="kpi-value mono" style={{ fontSize: 15 }}>
                      {formatInr(selectedSignal.eligible_entry_min)} –{" "}
                      {formatInr(selectedSignal.eligible_entry_max)}
                    </div>
                    <div className="kpi-sub">
                      Expires {formatTimestampIst(selectedSignal.forecast_expiry)}
                    </div>
                  </div>

                  <div className="kpi-card">
                    <div className="kpi-label">Profit Target</div>
                    <div className="kpi-value mono text-positive">
                      {formatInr(selectedSignal.profit_target)}
                    </div>
                    <div className="kpi-sub">
                      Net Est. {formatSignedPct(selectedSignal.estimated_net_return)}
                    </div>
                  </div>

                  <div className="kpi-card">
                    <div className="kpi-label">Risk Stop</div>
                    <div className="kpi-value mono text-negative">
                      {formatInr(selectedSignal.risk_threshold)}
                    </div>
                    <div className="kpi-sub">
                      Downside {forecast ? formatSignedPct(forecast.downside_estimate) : "—"}
                    </div>
                  </div>

                  <div className="kpi-card">
                    <div className="kpi-label">Max Paper Qty</div>
                    <div className="kpi-value mono">
                      {formatInteger(selectedSignal.estimated_quantity)} shares
                    </div>
                    <div className="kpi-sub">
                      Costs {totalCostPct !== null ? formatPct(totalCostPct, 2) : "—"}
                    </div>
                  </div>
                </div>
              </div>

              {/* Visual Forecast Chart First */}
              {detailLoading ? (
                <LoadingPanel label="Loading forecast chart..." />
              ) : (
                <PriceForecastChart forecast={forecast} marketData={marketData} />
              )}

              {/* Compact 2-Column Action Area: Forecast Numbers & Paper Trading */}
              <div className="grid-2">
                <div className="panel stack-md">
                  <h4 className="card-title">Forecast &amp; Position Breakdown</h4>
                  <div className="metrics-grid">
                    <div className="metric-tile">
                      <div className="metric-label">Central Target</div>
                      <div className="metric-value mono">
                        {finalPoint
                          ? formatInr(finalPoint.central_price)
                          : forecast
                            ? formatSignedPct(forecast.central_estimate)
                            : "—"}
                      </div>
                    </div>
                    <div className="metric-tile">
                      <div className="metric-label">Forecast Band</div>
                      <div className="metric-value small mono">
                        {finalPoint
                          ? `${formatInr(finalPoint.lower_price)} – ${formatInr(finalPoint.upper_price)}`
                          : "—"}
                      </div>
                    </div>
                    <div className="metric-tile">
                      <div className="metric-label">Gross / Net Return</div>
                      <div className="metric-value small mono">
                        {formatSignedPct(selectedSignal.estimated_gross_return)} /{" "}
                        {formatSignedPct(selectedSignal.estimated_net_return)}
                      </div>
                    </div>
                    <div className="metric-tile">
                      <div className="metric-label">Virtual Capital</div>
                      <div className="metric-value small mono">
                        {activePortfolio
                          ? formatInr(activePortfolio.initial_capital)
                          : "Sign in"}
                      </div>
                    </div>
                  </div>

                  <details className="accordion">
                    <summary>
                      <span>Signal Rules, Invalidation &amp; State Transition</span>
                      <span className="small muted">Expand</span>
                    </summary>
                    <div className="accordion-body stack-md small">
                      <div>
                        <strong>Entry Rule:</strong>{" "}
                        <span className="muted">
                          {sanitizeDisplayText(selectedSignal.entry_conditions)}
                        </span>
                      </div>
                      <div>
                        <strong>Exit / Invalidation:</strong>{" "}
                        <span className="muted">
                          {sanitizeDisplayText(selectedSignal.thesis_invalidation)}
                        </span>
                      </div>
                      {forecast ? (
                        <div>
                          <strong>Summary:</strong>{" "}
                          <span className="muted">
                            {sanitizeDisplayText(forecast.simple_explanation)}
                          </span>
                        </div>
                      ) : null}

                      {transitionError ? (
                        <ErrorBanner title="Transition Rejected" message={transitionError} />
                      ) : null}

                      {ALLOWED_TRANSITIONS[selectedSignal.state].length > 0 ? (
                        <form className="stack-sm" onSubmit={handleSignalTransition}>
                          <div className="grid-2">
                            <div className="field">
                              <label htmlFor="sig-target-state">Target State</label>
                              <select
                                id="sig-target-state"
                                className="select"
                                value={targetState}
                                onChange={(e) => setTargetState(e.target.value as SignalState)}
                              >
                                {ALLOWED_TRANSITIONS[selectedSignal.state].map((st) => (
                                  <option key={st} value={st}>
                                    {st}
                                  </option>
                                ))}
                              </select>
                            </div>
                            <div className="field">
                              <label htmlFor="sig-transition-reason">Transition Reason</label>
                              <input
                                id="sig-transition-reason"
                                className="input"
                                type="text"
                                required
                                minLength={3}
                                maxLength={500}
                                value={transitionReason}
                                onChange={(e) => setTransitionReason(e.target.value)}
                                placeholder="Reason for state change"
                              />
                            </div>
                          </div>
                          <div>
                            <button
                              type="submit"
                              className="btn btn-sm"
                              disabled={transitioning || transitionReason.trim().length < 3}
                            >
                              {transitioning ? "Updating..." : "Apply State Transition"}
                            </button>
                          </div>
                        </form>
                      ) : (
                        <div className="muted">Signal is in terminal state ({selectedSignal.state}).</div>
                      )}
                    </div>
                  </details>
                </div>

                {/* Paper Trading */}
                <div className="panel stack-md">
                  <div className="split-row">
                    <div className="row-wrap">
                      <Wallet size={16} aria-hidden="true" />
                      <h4 className="card-title">Paper Trading Simulator</h4>
                    </div>
                    <span className="badge badge-neutral">Virtual INR Only</span>
                  </div>

                  {!user ? (
                    <div className="stack-sm">
                      <p className="small muted" style={{ margin: 0 }}>
                        Sign in to simulate virtual trades with realistic Indian delivery fees,
                        slippage, and liquidity caps.
                      </p>
                      <div>
                        <button type="button" className="btn btn-primary btn-sm" onClick={onOpenAuth}>
                          Sign In for Paper Trading
                        </button>
                      </div>
                    </div>
                  ) : activePortfolio ? (
                    <div className="stack-md">
                      <div className="metrics-grid">
                        <div className="metric-tile">
                          <div className="metric-label">Cash</div>
                          <div className="metric-value mono">
                            {formatInr(activePortfolio.available_cash)}
                          </div>
                        </div>
                        <div className="metric-tile">
                          <div className="metric-label">Equity</div>
                          <div className="metric-value mono">
                            {formatInr(activePortfolio.total_equity)}
                          </div>
                        </div>
                        <div className="metric-tile">
                          <div className="metric-label">Drawdown</div>
                          <div className="metric-value mono">
                            {formatPct(activePortfolio.drawdown_pct, 2)}
                          </div>
                        </div>
                      </div>

                      {portfolios.length > 1 ? (
                        <div className="field">
                          <label htmlFor="paper-portfolio-select">Portfolio</label>
                          <select
                            id="paper-portfolio-select"
                            className="select"
                            value={activePortfolio.portfolio_id}
                            onChange={(e) => void handleSelectPortfolio(e.target.value)}
                          >
                            {portfolios.map((p) => (
                              <option key={p.portfolio_id} value={p.portfolio_id}>
                                {p.run_scope} · {formatInr(p.total_equity)}
                              </option>
                            ))}
                          </select>
                        </div>
                      ) : null}

                      {tradeMessage ? (
                        <div
                          className={`banner small ${tradeMessage.kind === "error" ? "banner-danger" : "banner-info"}`}
                          role="status"
                        >
                          {tradeMessage.text}
                        </div>
                      ) : null}

                      <form className="inline-form" onSubmit={handleSubmitPaperTrade}>
                        <div className="field" style={{ minWidth: 85 }}>
                          <label htmlFor="trade-side">Side</label>
                          <select
                            id="trade-side"
                            className="select"
                            value={tradeSide}
                            onChange={(e) => setTradeSide(e.target.value as TradeSide)}
                          >
                            <option value="BUY">BUY</option>
                            <option value="SELL">SELL</option>
                          </select>
                        </div>
                        <div className="field" style={{ minWidth: 90 }}>
                          <label htmlFor="trade-qty">Qty</label>
                          <input
                            id="trade-qty"
                            className="input mono"
                            type="number"
                            min={1}
                            max={1000000}
                            required
                            value={tradeQty}
                            onChange={(e) => setTradeQty(e.target.value)}
                          />
                        </div>
                        <div className="field" style={{ minWidth: 105 }}>
                          <label htmlFor="trade-order-type">Order</label>
                          <select
                            id="trade-order-type"
                            className="select"
                            value={orderType}
                            onChange={(e) => setOrderType(e.target.value as "MARKET" | "LIMIT")}
                          >
                            <option value="MARKET">MARKET</option>
                            <option value="LIMIT">LIMIT</option>
                          </select>
                        </div>
                        {orderType === "LIMIT" ? (
                          <div className="field" style={{ minWidth: 110 }}>
                            <label htmlFor="trade-limit">Limit (₹)</label>
                            <input
                              id="trade-limit"
                              className="input mono"
                              type="number"
                              step="0.05"
                              min="0.05"
                              required
                              value={limitPrice}
                              onChange={(e) => setLimitPrice(e.target.value)}
                            />
                          </div>
                        ) : null}
                        <button
                          type="submit"
                          className="btn btn-primary"
                          disabled={submittingTrade}
                        >
                          {submittingTrade ? "Sending..." : `Simulate ${tradeSide}`}
                        </button>
                      </form>

                      {(activePortfolio.positions.length > 0 || trades.length > 0) ? (
                        <details className="accordion">
                          <summary>
                            <span>
                              Positions ({activePortfolio.positions.length}) &amp; Trade History (
                              {trades.length})
                            </span>
                            <span className="small muted">Expand</span>
                          </summary>
                          <div className="accordion-body stack-md">
                            {activePortfolio.positions.length > 0 ? (
                              <div className="table-wrap">
                                <table>
                                  <thead>
                                    <tr>
                                      <th>Stock</th>
                                      <th>Qty</th>
                                      <th>Avg</th>
                                      <th>Value</th>
                                      <th>P&amp;L</th>
                                    </tr>
                                  </thead>
                                  <tbody className="mono small">
                                    {activePortfolio.positions.map((pos) => (
                                      <tr key={pos.instrument_id}>
                                        <td>{pos.ticker}</td>
                                        <td>{pos.quantity}</td>
                                        <td>{formatInr(pos.average_price)}</td>
                                        <td>{formatInr(pos.market_value)}</td>
                                        <td
                                          className={
                                            pos.unrealized_pnl >= 0
                                              ? "text-positive"
                                              : "text-negative"
                                          }
                                        >
                                          {formatInr(pos.unrealized_pnl)}
                                        </td>
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              </div>
                            ) : null}

                            {trades.length > 0 ? (
                              <div className="table-wrap">
                                <table>
                                  <thead>
                                    <tr>
                                      <th>Stock</th>
                                      <th>Side</th>
                                      <th>Status</th>
                                      <th>Qty</th>
                                      <th>Price</th>
                                      <th>Fees</th>
                                    </tr>
                                  </thead>
                                  <tbody className="mono small">
                                    {trades.slice(0, 8).map((t) => (
                                      <tr key={t.trade_id}>
                                        <td>{t.ticker}</td>
                                        <td>{t.side}</td>
                                        <td>{t.execution_status}</td>
                                        <td>
                                          {t.executed_quantity}/{t.requested_quantity}
                                        </td>
                                        <td>{formatInr(t.execution_price)}</td>
                                        <td>{formatInr(t.estimated_fees_and_taxes)}</td>
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              </div>
                            ) : null}
                          </div>
                        </details>
                      ) : null}
                    </div>
                  ) : (
                    <LoadingPanel label="Loading portfolio..." />
                  )}
                </div>
              </div>
            </div>
          ) : null}
        </div>
      )}
    </section>
  );
}
