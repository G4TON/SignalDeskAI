export type FactualStatus =
  | "VERIFIED"
  | "CONTRADICTED"
  | "UNVERIFIED"
  | "USER_CONFIRMED";

export type FakeDisputeStatus =
  | "CONFIRMED_FALSE"
  | "OFFICIALLY_DENIED"
  | "DISPUTED"
  | "NONE";

export type SecurityStatus =
  | "CLEAN"
  | "INJECTION_DETECTED"
  | "QUARANTINED"
  | "BLOCKED";

export type UserDecisionAction =
  | "RECHECK_LATER"
  | "CONFIRM_ASSUMPTION"
  | "USE_HYPOTHETICALLY"
  | "IGNORE";

export type SignalState =
  | "NO_SIGNAL"
  | "WATCH"
  | "BUY_CONDITION_MET"
  | "HOLD"
  | "EXIT_CONDITION_MET"
  | "CLOSED"
  | "EXPIRED"
  | "RECHECK_REQUIRED"
  | "WAIT";

export type RunScope = "BASELINE" | "SCENARIO";
export type AgentRole = "BULL" | "BEAR" | "JUDGE" | "RISK";
export type ReturnDefinition = "PRICE_RETURN" | "TOTAL_RETURN";

export type MarketSessionStatus =
  | "OPEN"
  | "CLOSED"
  | "HOLIDAY"
  | "PRE_OPEN"
  | "HALTED"
  | "SUSPENDED";

export type JobStatus =
  | "PENDING"
  | "RUNNING"
  | "COMPLETED"
  | "FAILED"
  | "TIMED_OUT";

export type ScanOutcomeStatus =
  | "OPPORTUNITY_FOUND"
  | "NO_RELIABLE_OPPORTUNITY"
  | "FAILED";

export type TradeSide = "BUY" | "SELL";
export type TradeExecutionStatus = "FILLED" | "PARTIAL_FILL" | "REJECTED";
export type ScenarioStatus = "ACTIVE" | "INVALIDATED";

export interface ErrorDetail {
  code: string;
  message: string;
  details?: Record<string, unknown> | null;
}

export interface ErrorResponse {
  error: ErrorDetail;
  request_id?: string | null;
  timestamp_utc: string;
}

export interface UserRegisterRequest {
  email: string;
  password: string;
  full_name: string;
}

export interface UserLoginRequest {
  email: string;
  password: string;
}

export interface UserPublic {
  user_id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  created_at: string;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  expires_in_seconds: number;
  user: UserPublic;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  database_ok: boolean;
  model_version: string;
  formula_version: string;
  signals_suspended: boolean;
  timestamp_utc: string;
}

export interface ModelReliabilityResponse {
  model_version: string;
  formula_version: string;
  evaluated_forecasts: number;
  directional_accuracy: number | null;
  mean_absolute_error: number | null;
  interval_coverage_rate: number | null;
  benchmark_excess_return: number | null;
  drift_score: number;
  is_calibrated: boolean;
  signals_suspended: boolean;
  suspension_reason: string | null;
  evaluated_at: string;
}

export interface OutcomeEvaluationRequest {
  forecast_id: string;
  realized_price: number;
  benchmark_return: number;
  realized_at: string;
}

export interface InstrumentOut {
  instrument_id: string;
  company_id: string;
  exchange: string;
  ticker: string;
  isin: string;
  company_name: string;
  sector: string;
  status: string;
  previous_tickers: string[];
  delisted_at: string | null;
}

export interface MarketDataRecordOut {
  snapshot_id: string;
  instrument_id: string;
  company_id: string;
  exchange: string;
  ticker: string;
  isin: string;
  provider: string;
  source_url: string;
  event_time: string;
  published_at: string;
  updated_at: string;
  fetched_at: string;
  timestamp_utc: string;
  currency: string;
  raw_price: number;
  adjusted_price: number;
  adjustment_basis: string;
  volume: number;
  corporate_action_id: string | null;
  source_version: string;
  is_cached_fallback: boolean;
  market_session_status: MarketSessionStatus;
  is_halted: boolean;
  circuit_limit_hit: boolean;
  data_freshness_seconds: number;
  avg_daily_volume_20d: number;
  volatility_annualized: number;
}

export interface ClaimSubmitRequest {
  instrument_id: string;
  source_url?: string | null;
  publisher_name?: string | null;
  title?: string | null;
  content: string;
  published_at?: string | null;
  acknowledge_no_confidential_info: boolean;
}

export interface ClaimEvidenceOut {
  evidence_id: string;
  source_id: string;
  source_version_id: string;
  source_url: string;
  publisher_identity: string;
  is_independent_source: boolean;
  syndicated_from_source_id: string | null;
  stance: string;
  exact_passage: string;
  published_at: string;
  fetched_at: string;
}

export interface ClaimOut {
  claim_id: string;
  instrument_id: string;
  user_id: string | null;
  claim_text: string;
  factual_status: FactualStatus;
  fake_dispute_status: FakeDisputeStatus;
  security_status: SecurityStatus;
  evidence_confidence: number;
  user_confidence: number | null;
  version: number;
  independent_source_count: number;
  total_source_count: number;
  contradiction_reason: string | null;
  security_notes: string | null;
  event_time: string | null;
  published_at: string | null;
  updated_at: string;
  fetched_at: string;
  evidences: ClaimEvidenceOut[];
}

export interface ClaimSubmissionResponse {
  confidentiality_warning: string;
  claims: ClaimOut[];
  quarantined_count: number;
}

export interface ClaimVerifyRequest {
  source_url?: string | null;
  publisher_name?: string | null;
  evidence_passage: string;
  stance: "SUPPORTS" | "CONTRADICTS" | "OFFICIAL_DENIAL" | "DISPUTED";
  conclusive_falsity_proven: boolean;
}

export interface UserDecisionRequest {
  action: UserDecisionAction;
  user_confidence: number;
  rationale?: string | null;
}

export interface UserDecisionResponse {
  decision_id: string;
  claim_id: string;
  action: UserDecisionAction;
  factual_status: FactualStatus;
  evidence_confidence: number;
  user_confidence: number;
  baseline_excluded: boolean;
  confidentiality_warning: string;
  decided_at: string;
}

export interface ConfirmPrepareResponse {
  claim_id: string;
  original_claim_text: string;
  factual_status: FactualStatus;
  fake_dispute_status: FakeDisputeStatus;
  contradiction_or_falsity_reason: string;
  evidence_version: number;
  original_evidence: ClaimEvidenceOut[];
  challenge_token: string;
  challenge_expires_at: string;
  available_actions: string[];
  disclaimer: string;
}

export interface ConfirmCompleteRequest {
  challenge_token: string;
  evidence_version: number;
  proceed_hypothetically: boolean;
  explicit_acknowledgement: boolean;
  user_confidence: number;
}

export interface ConfirmCompleteResponse {
  decision_id: string;
  claim_id: string;
  proceed_hypothetically: boolean;
  recorded_at: string;
  evidence_version: number;
  baseline_unaffected: boolean;
  message: string;
}

export interface EvidenceOverviewResponse {
  instrument_id: string;
  claims: ClaimOut[];
  independent_sources_count: number;
  syndicated_copies_count: number;
  retrieved_at: string;
}

export interface AgentArgumentOut {
  message_id: string;
  agent_identity: string;
  authorized_role: AgentRole;
  timestamp_utc: string;
  schema_version: string;
  evidence_ids: string[];
  summary: string;
  key_points: string[];
  risk_flags: string[];
}

export interface ForecastPoint {
  day_offset: number;
  date_label: string;
  lower_price: number;
  central_price: number;
  upper_price: number;
  downside_price: number;
}

export interface ForecastOut {
  forecast_id: string;
  run_scope: RunScope;
  baseline_forecast_id: string | null;
  scenario_id: string | null;
  instrument_id: string;
  ticker: string;
  starting_price: number;
  price_timestamp: string;
  return_definition: ReturnDefinition;
  forecast_horizon: string;
  benchmark: string;
  expected_return: number;
  lower_estimate: number;
  central_estimate: number;
  upper_estimate: number;
  downside_estimate: number;
  forecast_uncertainty: number;
  probability_positive: number;
  transaction_cost_assumptions: Record<string, number>;
  evidence_ids: string[];
  market_snapshot_id: string;
  model_version: string;
  formula_version: string;
  generated_at: string;
  calibration_notice: string;
  simple_explanation: string;
  projected_series: ForecastPoint[];
  agent_debate: AgentArgumentOut[];
}

export interface ForecastRerunRequest {
  forecast_horizon: "7D" | "30D" | "90D";
  scenario_id?: string | null;
  return_definition: ReturnDefinition;
}

export interface ScanStartRequest {
  forecast_horizon: "7D" | "30D" | "90D";
  universe_filter: string;
}

export interface ScanCandidateOut {
  instrument_id: string;
  ticker: string;
  company_name: string;
  sector: string;
  forecast_id: string | null;
  expected_net_return: number | null;
  downside_estimate: number | null;
  risk_adjusted_score: number | null;
  excluded: boolean;
  exclusion_reason: string | null;
}

export interface ScanCoverageOut {
  scan_id: string;
  total_eligible: number;
  scanned_count: number;
  analyzed_count: number;
  excluded_count: number;
  exclusion_reasons: Record<string, number>;
  data_timestamps: Record<string, string>;
  forecast_horizon: string;
  ranking_criteria: string;
  risk_summary: string;
}

export interface ScanResultOut {
  scan_id: string;
  job_id: string;
  status: JobStatus;
  outcome_status: ScanOutcomeStatus | null;
  forecast_horizon: string;
  winner: ScanCandidateOut | null;
  risk_adjusted_alternative: ScanCandidateOut | null;
  candidates: ScanCandidateOut[];
  coverage: ScanCoverageOut;
  started_at: string;
  completed_at: string | null;
}

export interface SignalOut {
  signal_id: string;
  instrument_id: string;
  ticker: string;
  forecast_id: string;
  run_scope: RunScope;
  scenario_id: string | null;
  state: SignalState;
  entry_conditions: string;
  eligible_entry_min: number;
  eligible_entry_max: number;
  profit_target: number;
  risk_threshold: number;
  thesis_invalidation: string;
  forecast_expiry: string;
  estimated_quantity: number;
  estimated_gross_return: number;
  estimated_net_return: number;
  recheck_reason: string | null;
  updated_at: string;
}

export interface SignalTransitionRequest {
  target_state: SignalState;
  reason: string;
}

export interface ScenarioCreateRequest {
  name: string;
  baseline_forecast_id: string;
  included_claim_ids: string[];
  notes?: string | null;
}

export interface MarketShockRequest {
  shock_name: string;
  price_shock_pct: number;
  volatility_multiplier: number;
  sentiment_delta: number;
  description: string;
}

export interface ScenarioWithdrawRequest {
  claim_id?: string | null;
  reason: string;
}

export interface ScenarioShockEntry {
  shock_id?: string;
  shock_name: string;
  price_shock_pct: number;
  volatility_multiplier: number;
  sentiment_delta: number;
  description: string;
  applied_at?: string;
}

export interface ScenarioOut {
  scenario_id: string;
  user_id: string;
  name: string;
  status: ScenarioStatus;
  baseline_forecast_id: string;
  baseline_snapshot_id: string;
  included_claim_ids: string[];
  latest_scenario_forecast_id: string | null;
  shocks_applied: ScenarioShockEntry[];
  created_at: string;
  updated_at: string;
}

export interface PaperPositionOut {
  instrument_id: string;
  ticker: string;
  sector: string;
  quantity: number;
  average_price: number;
  market_value: number;
  unrealized_pnl: number;
}

export interface PaperPortfolioOut {
  portfolio_id: string;
  user_id: string;
  run_scope: RunScope;
  scenario_id: string | null;
  initial_capital: number;
  available_cash: number;
  total_equity: number;
  drawdown_pct: number;
  positions: PaperPositionOut[];
  paper_trading_disclaimer: string;
}

export interface PaperTradeRequest {
  portfolio_id: string;
  instrument_id: string;
  side: TradeSide;
  quantity: number;
  order_type: "MARKET" | "LIMIT";
  limit_price?: number | null;
  signal_id?: string | null;
}

export interface PaperTradeOut {
  trade_id: string;
  portfolio_id: string;
  instrument_id: string;
  ticker: string;
  side: TradeSide;
  requested_quantity: number;
  executed_quantity: number;
  execution_status: TradeExecutionStatus;
  reference_price: number;
  execution_price: number;
  estimated_fees_and_taxes: number;
  slippage_cost: number;
  spread_cost: number;
  rejection_reason: string | null;
  execution_assumptions: Record<string, unknown>;
  executed_at: string;
}

export interface AuditEntryOut {
  audit_id: string;
  sequence_no: number;
  actor_user_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string;
  run_scope: string;
  payload_summary: Record<string, unknown>;
  prev_hash: string;
  entry_hash: string;
  created_at: string;
}

export interface AuditHistoryResponse {
  chain_valid: boolean;
  total_entries: number;
  entries: AuditEntryOut[];
}
