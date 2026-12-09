import type {
  AuditHistoryResponse,
  AuthTokenResponse,
  ClaimOut,
  ClaimSubmissionResponse,
  ClaimSubmitRequest,
  ClaimVerifyRequest,
  ConfirmCompleteRequest,
  ConfirmCompleteResponse,
  ConfirmPrepareResponse,
  EvidenceOverviewResponse,
  FactualStatus,
  FakeDisputeStatus,
  ForecastOut,
  ForecastRerunRequest,
  HealthResponse,
  InstrumentOut,
  MarketDataRecordOut,
  MarketShockRequest,
  ModelReliabilityResponse,
  OutcomeEvaluationRequest,
  PaperPortfolioOut,
  PaperTradeOut,
  PaperTradeRequest,
  RunScope,
  ScanCoverageOut,
  ScanResultOut,
  ScanStartRequest,
  ScenarioCreateRequest,
  ScenarioOut,
  ScenarioWithdrawRequest,
  SecurityStatus,
  SignalOut,
  SignalTransitionRequest,
  UserDecisionRequest,
  UserDecisionResponse,
  UserLoginRequest,
  UserPublic,
  UserRegisterRequest,
} from "../types/api";
import { apiRequest } from "./client";

const API_V1 = "/api/v1";

export const api = {
  // Health & Reliability
  getHealth: (): Promise<HealthResponse> => apiRequest(`${API_V1}/health`),
  getReliability: (): Promise<ModelReliabilityResponse> =>
    apiRequest(`${API_V1}/reliability`),
  evaluateOutcome: (
    payload: OutcomeEvaluationRequest,
  ): Promise<ModelReliabilityResponse> =>
    apiRequest(`${API_V1}/reliability/evaluate`, {
      method: "POST",
      body: payload,
    }),

  // Auth
  register: (payload: UserRegisterRequest): Promise<AuthTokenResponse> =>
    apiRequest(`${API_V1}/auth/register`, { method: "POST", body: payload }),
  login: (payload: UserLoginRequest): Promise<AuthTokenResponse> =>
    apiRequest(`${API_V1}/auth/login`, { method: "POST", body: payload }),
  logout: (): Promise<void> =>
    apiRequest(`${API_V1}/auth/logout`, { method: "POST" }),
  me: (): Promise<UserPublic> => apiRequest(`${API_V1}/auth/me`),

  // Market Data & Instruments
  listInstruments: (): Promise<InstrumentOut[]> =>
    apiRequest(`${API_V1}/instruments`),
  getMarketData: (
    instrumentId: string,
    useFallbackOnly = false,
  ): Promise<MarketDataRecordOut> =>
    apiRequest(
      `${API_V1}/instruments/${encodeURIComponent(instrumentId)}/market-data?use_fallback_only=${String(useFallbackOnly)}`,
    ),

  // Stock Scanner
  startScan: (
    payload: ScanStartRequest,
    idempotencyKey?: string,
  ): Promise<ScanResultOut> =>
    apiRequest(`${API_V1}/scans`, {
      method: "POST",
      body: payload,
      headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
      timeoutMs: 45_000,
    }),
  listScans: (): Promise<ScanResultOut[]> => apiRequest(`${API_V1}/scans`),
  getScan: (scanId: string): Promise<ScanResultOut> =>
    apiRequest(`${API_V1}/scans/${encodeURIComponent(scanId)}`),
  getScanCoverage: (scanId: string): Promise<ScanCoverageOut> =>
    apiRequest(`${API_V1}/scans/${encodeURIComponent(scanId)}/coverage`),

  // Signals & Forecasts
  listSignals: (params?: {
    run_scope?: RunScope;
    instrument_id?: string;
  }): Promise<SignalOut[]> => {
    const q = new URLSearchParams();
    if (params?.run_scope) q.set("run_scope", params.run_scope);
    if (params?.instrument_id) q.set("instrument_id", params.instrument_id);
    const qs = q.toString();
    return apiRequest(`${API_V1}/signals${qs ? `?${qs}` : ""}`);
  },
  getSignal: (signalId: string): Promise<SignalOut> =>
    apiRequest(`${API_V1}/signals/${encodeURIComponent(signalId)}`),
  transitionSignal: (
    signalId: string,
    payload: SignalTransitionRequest,
  ): Promise<SignalOut> =>
    apiRequest(`${API_V1}/signals/${encodeURIComponent(signalId)}/transition`, {
      method: "POST",
      body: payload,
    }),
  getForecast: (forecastId: string): Promise<ForecastOut> =>
    apiRequest(`${API_V1}/forecasts/${encodeURIComponent(forecastId)}`),
  rerunForecast: (
    instrumentId: string,
    payload: ForecastRerunRequest,
  ): Promise<ForecastOut> =>
    apiRequest(
      `${API_V1}/forecasts/${encodeURIComponent(instrumentId)}/rerun`,
      {
        method: "POST",
        body: payload,
        timeoutMs: 30_000,
      },
    ),

  // Claims, Verification & Double Confirmation
  submitClaims: (payload: ClaimSubmitRequest): Promise<ClaimSubmissionResponse> =>
    apiRequest(`${API_V1}/claims/submit`, { method: "POST", body: payload }),
  listClaims: (params?: {
    instrument_id?: string;
    factual_status?: FactualStatus;
    fake_dispute_status?: FakeDisputeStatus;
    security_status?: SecurityStatus;
  }): Promise<ClaimOut[]> => {
    const q = new URLSearchParams();
    if (params?.instrument_id) q.set("instrument_id", params.instrument_id);
    if (params?.factual_status) q.set("factual_status", params.factual_status);
    if (params?.fake_dispute_status) {
      q.set("fake_dispute_status", params.fake_dispute_status);
    }
    if (params?.security_status) q.set("security_status", params.security_status);
    const qs = q.toString();
    return apiRequest(`${API_V1}/claims${qs ? `?${qs}` : ""}`);
  },
  getClaim: (claimId: string): Promise<ClaimOut> =>
    apiRequest(`${API_V1}/claims/${encodeURIComponent(claimId)}`),
  verifyClaim: (claimId: string, payload: ClaimVerifyRequest): Promise<ClaimOut> =>
    apiRequest(`${API_V1}/claims/${encodeURIComponent(claimId)}/verify`, {
      method: "POST",
      body: payload,
    }),
  recheckClaim: (claimId: string): Promise<ClaimOut> =>
    apiRequest(`${API_V1}/claims/${encodeURIComponent(claimId)}/recheck`, {
      method: "POST",
    }),
  decideOnClaim: (
    claimId: string,
    payload: UserDecisionRequest,
  ): Promise<UserDecisionResponse> =>
    apiRequest(`${API_V1}/claims/${encodeURIComponent(claimId)}/decision`, {
      method: "POST",
      body: payload,
    }),
  confirmPrepare: (claimId: string): Promise<ConfirmPrepareResponse> =>
    apiRequest(`${API_V1}/claims/${encodeURIComponent(claimId)}/confirm-prepare`, {
      method: "POST",
    }),
  confirmComplete: (
    claimId: string,
    payload: ConfirmCompleteRequest,
  ): Promise<ConfirmCompleteResponse> =>
    apiRequest(`${API_V1}/claims/${encodeURIComponent(claimId)}/confirm-complete`, {
      method: "POST",
      body: payload,
    }),
  getEvidenceOverview: (instrumentId: string): Promise<EvidenceOverviewResponse> =>
    apiRequest(`${API_V1}/evidence/${encodeURIComponent(instrumentId)}`),

  // Scenarios
  createScenario: (payload: ScenarioCreateRequest): Promise<ScenarioOut> =>
    apiRequest(`${API_V1}/scenarios`, { method: "POST", body: payload }),
  listScansOrScenarios: (): Promise<ScenarioOut[]> =>
    apiRequest(`${API_V1}/scenarios`),
  listScenarios: (): Promise<ScenarioOut[]> => apiRequest(`${API_V1}/scenarios`),
  getScenario: (scenarioId: string): Promise<ScenarioOut> =>
    apiRequest(`${API_V1}/scenarios/${encodeURIComponent(scenarioId)}`),
  applyMarketShock: (
    scenarioId: string,
    payload: MarketShockRequest,
  ): Promise<ForecastOut> =>
    apiRequest(`${API_V1}/scenarios/${encodeURIComponent(scenarioId)}/shocks`, {
      method: "POST",
      body: payload,
    }),
  withdrawScenarioAssumption: (
    scenarioId: string,
    payload: ScenarioWithdrawRequest,
  ): Promise<ScenarioOut> =>
    apiRequest(
      `${API_V1}/scenarios/${encodeURIComponent(scenarioId)}/withdraw-assumption`,
      { method: "POST", body: payload },
    ),

  // Paper Trading
  listPortfolios: (): Promise<PaperPortfolioOut[]> =>
    apiRequest(`${API_V1}/portfolios`),
  submitPaperTrade: (payload: PaperTradeRequest): Promise<PaperTradeOut> =>
    apiRequest(`${API_V1}/portfolios/trades`, { method: "POST", body: payload }),
  listPortfolioTrades: (portfolioId: string): Promise<PaperTradeOut[]> =>
    apiRequest(`${API_V1}/portfolios/${encodeURIComponent(portfolioId)}/trades`),

  // Audit
  getAuditHistory: (limit = 50): Promise<AuditHistoryResponse> =>
    apiRequest(`${API_V1}/audit?limit=${limit}`),
};
