import { useId, useState } from "react";
import type { ForecastOut, ForecastPoint, MarketDataRecordOut } from "../types/api";
import { formatInr, formatPct, formatSignedPct, formatTimestampIst } from "../utils/format";

interface PriceForecastChartProps {
  forecast: ForecastOut | null;
  marketData?: MarketDataRecordOut | null;
}

function isValidForecastPoint(pt: ForecastPoint): boolean {
  return (
    Number.isFinite(pt.day_offset) &&
    typeof pt.date_label === "string" &&
    pt.date_label.trim().length > 0 &&
    Number.isFinite(pt.lower_price) &&
    Number.isFinite(pt.central_price) &&
    Number.isFinite(pt.upper_price) &&
    Number.isFinite(pt.downside_price) &&
    pt.lower_price > 0 &&
    pt.central_price > 0 &&
    pt.upper_price > 0 &&
    pt.downside_price > 0 &&
    pt.lower_price <= pt.upper_price
  );
}

export function PriceForecastChart({ forecast, marketData }: PriceForecastChartProps) {
  const chartTitleId = useId();
  const [activeIndex, setActiveIndex] = useState<number | null>(null);
  const [showDataTable, setShowDataTable] = useState(false);

  if (!forecast) {
    return (
      <div className="panel-elevated stack-sm" role="status">
        <strong>Price &amp; Forecast Chart Unavailable</strong>
        <p className="muted small" style={{ margin: 0 }}>
          No forecast run is selected. Run an analysis or select a signal to view backend-computed
          price projections.
        </p>
      </div>
    );
  }

  const series = Array.isArray(forecast.projected_series) ? forecast.projected_series : [];
  const allPointsValid = series.length >= 2 && series.every(isValidForecastPoint);
  const startPriceValid = Number.isFinite(forecast.starting_price) && forecast.starting_price > 0;

  if (!allPointsValid || !startPriceValid) {
    return (
      <div className="banner banner-warning" role="status">
        <div className="stack-sm">
          <strong>Incomplete or Invalid Chart Data</strong>
          <p className="small" style={{ margin: 0 }}>
            The backend forecast response did not contain a valid multi-point price trajectory (
            {series.length} point(s) received). No synthetic price points are generated on the
            frontend.
          </p>
        </div>
      </div>
    );
  }

  const width = 760;
  const height = 290;
  const pad = { top: 22, right: 24, bottom: 44, left: 82 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const allValues = [
    forecast.starting_price,
    ...series.flatMap((p) => [p.lower_price, p.central_price, p.upper_price, p.downside_price]),
  ];
  const rawMin = Math.min(...allValues);
  const rawMax = Math.max(...allValues);
  const span = Math.max(1, rawMax - rawMin);
  const yMin = Math.max(0, rawMin - span * 0.12);
  const yMax = rawMax + span * 0.12;

  const minDay = series[0]?.day_offset ?? 0;
  const maxDay = Math.max(minDay + 1, series[series.length - 1]?.day_offset ?? 1);

  const xForDay = (day: number) => pad.left + ((day - minDay) / (maxDay - minDay)) * plotW;
  const yForPrice = (price: number) =>
    pad.top + plotH - ((price - yMin) / Math.max(1e-6, yMax - yMin)) * plotH;

  const pathFor = (accessor: (p: ForecastPoint) => number) =>
    series
      .map((pt, idx) => `${idx === 0 ? "M" : "L"}${xForDay(pt.day_offset).toFixed(1)},${yForPrice(accessor(pt)).toFixed(1)}`)
      .join(" ");

  const upperPoints = series.map(
    (pt) => `${xForDay(pt.day_offset).toFixed(1)},${yForPrice(pt.upper_price).toFixed(1)}`,
  );
  const lowerPointsReversed = [...series]
    .reverse()
    .map((pt) => `${xForDay(pt.day_offset).toFixed(1)},${yForPrice(pt.lower_price).toFixed(1)}`);
  const bandPolygon = [...upperPoints, ...lowerPointsReversed].join(" ");

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => yMin + t * (yMax - yMin));
  const xTickIndices = Array.from(
    new Set([0, Math.floor((series.length - 1) / 2), series.length - 1]),
  );

  const refY = yForPrice(forecast.starting_price);
  const activePt = activeIndex !== null ? series[activeIndex] ?? null : null;

  return (
    <div className="panel-elevated stack-md">
      <div className="split-row">
        <div>
          <h4 id={chartTitleId} className="card-title">
            {forecast.ticker} — Reference Snapshot &amp; {forecast.forecast_horizon} Projected Price Range (INR)
          </h4>
          <div className="small muted">
            Price Unit: INR (₹) · Benchmark: {forecast.benchmark} · Horizon: {forecast.forecast_horizon} ·
            Uncertainty (σ): {formatPct(forecast.forecast_uncertainty, 2)}
          </div>
        </div>
        <div className="row-wrap">
          <span className="badge badge-info mono">
            Last Update: {formatTimestampIst(marketData?.event_time ?? forecast.price_timestamp)}
          </span>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setShowDataTable((v) => !v)}
            aria-expanded={showDataTable}
          >
            {showDataTable ? "Hide Price Table" : "View Price Table"}
          </button>
        </div>
      </div>

      {/* Legend */}
      <div className="row-wrap small" aria-label="Chart series legend">
        <span className="row-wrap">
          <svg width="20" height="10" aria-hidden="true">
            <circle cx="5" cy="5" r="4" fill="#e2e8f0" />
            <line x1="9" y1="5" x2="20" y2="5" stroke="#94a3b8" strokeWidth="1.5" />
          </svg>
          <span>Historical Reference Snapshot ({formatInr(forecast.starting_price)})</span>
        </span>
        <span className="row-wrap">
          <svg width="22" height="10" aria-hidden="true">
            <line
              x1="0"
              y1="5"
              x2="22"
              y2="5"
              stroke="#38bdf8"
              strokeWidth="2.5"
              strokeDasharray="6 3"
            />
          </svg>
          <span>Central Forecast ({formatSignedPct(forecast.central_estimate)})</span>
        </span>
        <span className="row-wrap">
          <svg width="22" height="12" aria-hidden="true">
            <rect x="0" y="1" width="22" height="10" fill="rgba(56, 189, 248, 0.22)" stroke="#38bdf8" strokeOpacity="0.45" />
          </svg>
          <span>Lower–Upper Range ({formatSignedPct(forecast.lower_estimate)} to {formatSignedPct(forecast.upper_estimate)})</span>
        </span>
        <span className="row-wrap">
          <svg width="22" height="10" aria-hidden="true">
            <line
              x1="0"
              y1="5"
              x2="22"
              y2="5"
              stroke="#f87171"
              strokeWidth="2"
              strokeDasharray="2 3"
            />
          </svg>
          <span>Downside Scenario ({formatSignedPct(forecast.downside_estimate)})</span>
        </span>
      </div>

      {/* Interactive SVG */}
      <div style={{ width: "100%", overflowX: "auto" }}>
        <svg
          viewBox={`0 0 ${width} ${height}`}
          role="img"
          aria-labelledby={chartTitleId}
          style={{ width: "100%", minWidth: 520, height: "auto", display: "block" }}
          onMouseLeave={() => setActiveIndex(null)}
        >
          {/* Horizontal gridlines & INR Y-axis */}
          {yTicks.map((val, idx) => {
            const y = yForPrice(val);
            return (
              <g key={idx}>
                <line
                  x1={pad.left}
                  y1={y}
                  x2={width - pad.right}
                  y2={y}
                  stroke="#1f2b3d"
                  strokeDasharray="3 3"
                />
                <text
                  x={pad.left - 8}
                  y={y + 4}
                  textAnchor="end"
                  fill="#9fb0c7"
                  fontSize="11"
                  fontFamily="IBM Plex Mono, monospace"
                >
                  ₹{val.toLocaleString("en-IN", { maximumFractionDigits: 0 })}
                </text>
              </g>
            );
          })}

          {/* Reference historical starting price horizontal line */}
          <line
            x1={pad.left}
            y1={refY}
            x2={width - pad.right}
            y2={refY}
            stroke="#94a3b8"
            strokeOpacity="0.45"
            strokeWidth="1.2"
          />

          {/* Uncertainty band polygon (Lower to Upper) */}
          <polygon points={bandPolygon} fill="rgba(56, 189, 248, 0.16)" />
          <path d={pathFor((p) => p.upper_price)} fill="none" stroke="#38bdf8" strokeOpacity="0.45" strokeWidth="1.2" />
          <path d={pathFor((p) => p.lower_price)} fill="none" stroke="#38bdf8" strokeOpacity="0.45" strokeWidth="1.2" />

          {/* Downside scenario dashed red */}
          <path
            d={pathFor((p) => p.downside_price)}
            fill="none"
            stroke="#f87171"
            strokeWidth="2"
            strokeDasharray="3 4"
          />

          {/* Central forecast dashed sky-blue (visually distinct from solid historical anchor) */}
          <path
            d={pathFor((p) => p.central_price)}
            fill="none"
            stroke="#38bdf8"
            strokeWidth="2.5"
            strokeDasharray="7 4"
          />

          {/* Historical / Reference Anchor Point at Day 0 */}
          <circle
            cx={xForDay(minDay)}
            cy={refY}
            r="5.5"
            fill="#eef2f6"
            stroke="#080c12"
            strokeWidth="2"
          />
          <text
            x={xForDay(minDay) + 8}
            y={refY - 8}
            fill="#eef2f6"
            fontSize="10.5"
            fontFamily="IBM Plex Mono, monospace"
          >
            Ref: {formatInr(forecast.starting_price)}
          </text>

          {/* X-axis labels */}
          {xTickIndices.map((idx) => {
            const pt = series[idx];
            if (!pt) return null;
            const x = xForDay(pt.day_offset);
            return (
              <g key={pt.day_offset}>
                <line x1={x} y1={pad.top + plotH} x2={x} y2={pad.top + plotH + 5} stroke="#475569" />
                <text
                  x={x}
                  y={pad.top + plotH + 18}
                  textAnchor={idx === 0 ? "start" : idx === series.length - 1 ? "end" : "middle"}
                  fill="#9fb0c7"
                  fontSize="11"
                  fontFamily="IBM Plex Mono, monospace"
                >
                  {pt.date_label} (+{pt.day_offset}D)
                </text>
              </g>
            );
          })}

          {/* Interactive hover/focus points */}
          {series.map((pt, idx) => {
            const cx = xForDay(pt.day_offset);
            const cy = yForPrice(pt.central_price);
            const isActive = activeIndex === idx;
            return (
              <g key={pt.day_offset}>
                {isActive ? (
                  <line
                    x1={cx}
                    y1={pad.top}
                    x2={cx}
                    y2={pad.top + plotH}
                    stroke="#38bdf8"
                    strokeOpacity="0.5"
                  />
                ) : null}
                <circle
                  cx={cx}
                  cy={cy}
                  r={isActive ? 5 : 3}
                  fill="#38bdf8"
                  tabIndex={0}
                  role="button"
                  aria-label={`Day +${pt.day_offset} (${pt.date_label}): Central ${formatInr(pt.central_price)}, Range ${formatInr(pt.lower_price)} to ${formatInr(pt.upper_price)}, Downside ${formatInr(pt.downside_price)}`}
                  onMouseEnter={() => setActiveIndex(idx)}
                  onFocus={() => setActiveIndex(idx)}
                  onBlur={() => setActiveIndex(null)}
                />
              </g>
            );
          })}
        </svg>
      </div>

      {/* Point readout */}
      <div className="split-row small" aria-live="polite">
        {activePt ? (
          <div className="row-wrap mono">
            <strong>
              +{activePt.day_offset}D ({activePt.date_label}):
            </strong>
            <span>Central {formatInr(activePt.central_price)}</span>
            <span>
              · Band {formatInr(activePt.lower_price)} – {formatInr(activePt.upper_price)}
            </span>
            <span className="text-negative">· Downside {formatInr(activePt.downside_price)}</span>
          </div>
        ) : (
          <span className="muted">
            Hover or focus any projected point to inspect INR forecast intervals.
          </span>
        )}
        <span className="muted">
          Note: Historical anchor uses the verified backend market snapshot; no historical bars are
          fabricated.
        </span>
      </div>

      <div className="small muted">{forecast.calibration_notice}</div>

      {showDataTable ? (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Day</th>
                <th>Date</th>
                <th>Downside (INR)</th>
                <th>Lower Range (INR)</th>
                <th>Central Forecast (INR)</th>
                <th>Upper Range (INR)</th>
              </tr>
            </thead>
            <tbody className="mono">
              {series.map((pt) => (
                <tr key={pt.day_offset}>
                  <td>+{pt.day_offset}D</td>
                  <td>{pt.date_label}</td>
                  <td className="text-negative">{formatInr(pt.downside_price)}</td>
                  <td>{formatInr(pt.lower_price)}</td>
                  <td>{formatInr(pt.central_price)}</td>
                  <td>{formatInr(pt.upper_price)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}
