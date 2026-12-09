# SignalDesk AI — Frontend Application

React + TypeScript + Vite frontend for SignalDesk AI, consuming the canonical FastAPI backend contract (`docs/api/openapi.yaml`).

## Sections
1. **Find Best Opportunity** — One-click baseline stock scanner with scan progress, universe coverage, exclusion reasons, data freshness, top return candidate, risk-adjusted alternative, and `NO_RELIABLE_OPPORTUNITY` handling.
2. **Buy / Sell Signals** — Backend-driven signal lifecycle (`NO_SIGNAL`, `WATCH`, `BUY_CONDITION_MET`, `HOLD`, `EXIT_CONDITION_MET`, `CLOSED`, `EXPIRED`, `RECHECK_REQUIRED`, `WAIT`), entry/exit/position/forecast displays, INR price & uncertainty chart, and manual paper-trading simulation.
3. **Research & Evidence** — 3-axis claim verification (`factual_status`, `fake_dispute_status`, `security_status`), unverified claim decisions, two-stage confirmed-fake confirmation workflow, 4-agent debate (`BULL`, `BEAR`, `RISK`, `JUDGE`), Baseline vs. Scenario isolation, model reliability monitor, and SHA-256 audit trail.

## Local Development

```bash
cd frontend
cp .env.example .env
npm install
npm run dev
```

The dev server runs on `http://localhost:5173` (matching `SIGNALDESK_CORS_ORIGINS`) and proxies `/api` requests to `http://127.0.0.1:8000`.

## Tests & Production Build

```bash
npm test
npm run build
```
