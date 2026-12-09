import {
  AlertOctagon,
  AlertTriangle,
  Ban,
  CheckCircle2,
  Clock,
  Eye,
  HelpCircle,
  Lock,
  PauseCircle,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  XCircle,
} from "lucide-react";
import type {
  FactualStatus,
  FakeDisputeStatus,
  RunScope,
  SecurityStatus,
  SignalState,
} from "../types/api";

export function SignalStateBadge({ state }: { state: SignalState }) {
  switch (state) {
    case "BUY_CONDITION_MET":
      return (
        <span className="badge badge-positive" aria-label={`Signal state: ${state}`}>
          <TrendingUp size={13} aria-hidden="true" />
          BUY_CONDITION_MET
        </span>
      );
    case "HOLD":
      return (
        <span className="badge badge-info" aria-label={`Signal state: ${state}`}>
          <CheckCircle2 size={13} aria-hidden="true" />
          HOLD
        </span>
      );
    case "WATCH":
      return (
        <span className="badge badge-warning" aria-label={`Signal state: ${state}`}>
          <Eye size={13} aria-hidden="true" />
          WATCH
        </span>
      );
    case "EXIT_CONDITION_MET":
      return (
        <span className="badge badge-negative" aria-label={`Signal state: ${state}`}>
          <AlertOctagon size={13} aria-hidden="true" />
          EXIT_CONDITION_MET
        </span>
      );
    case "RECHECK_REQUIRED":
      return (
        <span className="badge badge-warning" aria-label={`Signal state: ${state}`}>
          <RefreshCw size={13} aria-hidden="true" />
          RECHECK_REQUIRED
        </span>
      );
    case "WAIT":
      return (
        <span className="badge badge-warning" aria-label={`Signal state: ${state}`}>
          <PauseCircle size={13} aria-hidden="true" />
          WAIT
        </span>
      );
    case "EXPIRED":
      return (
        <span className="badge badge-neutral" aria-label={`Signal state: ${state}`}>
          <Clock size={13} aria-hidden="true" />
          EXPIRED
        </span>
      );
    case "CLOSED":
      return (
        <span className="badge badge-neutral" aria-label={`Signal state: ${state}`}>
          <Lock size={13} aria-hidden="true" />
          CLOSED
        </span>
      );
    case "NO_SIGNAL":
    default:
      return (
        <span className="badge badge-neutral" aria-label={`Signal state: ${state}`}>
          <HelpCircle size={13} aria-hidden="true" />
          NO_SIGNAL
        </span>
      );
  }
}

export function FactualStatusBadge({ status }: { status: FactualStatus }) {
  switch (status) {
    case "VERIFIED":
      return (
        <span className="badge badge-positive" title="Factual status: Independently verified">
          <CheckCircle2 size={12} aria-hidden="true" />
          Factual: VERIFIED
        </span>
      );
    case "CONTRADICTED":
      return (
        <span className="badge badge-negative" title="Factual status: Contradicted by evidence">
          <XCircle size={12} aria-hidden="true" />
          Factual: CONTRADICTED
        </span>
      );
    case "USER_CONFIRMED":
      return (
        <span
          className="badge badge-scenario"
          title="Factual status: User-confirmed only (not independently verified)"
        >
          <Sparkles size={12} aria-hidden="true" />
          Factual: USER_CONFIRMED (Not Indep. Verified)
        </span>
      );
    case "UNVERIFIED":
    default:
      return (
        <span className="badge badge-warning" title="Factual status: Unverified">
          <HelpCircle size={12} aria-hidden="true" />
          Factual: UNVERIFIED
        </span>
      );
  }
}

export function FakeDisputeBadge({ status }: { status: FakeDisputeStatus }) {
  switch (status) {
    case "CONFIRMED_FALSE":
      return (
        <span className="badge badge-negative" title="Fake/Dispute status: Confirmed false">
          <AlertOctagon size={12} aria-hidden="true" />
          Fake/Dispute: CONFIRMED_FALSE
        </span>
      );
    case "OFFICIALLY_DENIED":
      return (
        <span
          className="badge badge-warning"
          title="Fake/Dispute status: Officially denied (denial alone is not conclusive proof)"
        >
          <AlertTriangle size={12} aria-hidden="true" />
          Fake/Dispute: OFFICIALLY_DENIED
        </span>
      );
    case "DISPUTED":
      return (
        <span className="badge badge-warning" title="Fake/Dispute status: Disputed">
          <AlertTriangle size={12} aria-hidden="true" />
          Fake/Dispute: DISPUTED
        </span>
      );
    case "NONE":
    default:
      return (
        <span className="badge badge-neutral" title="Fake/Dispute status: None">
          <CheckCircle2 size={12} aria-hidden="true" />
          Fake/Dispute: NONE
        </span>
      );
  }
}

export function SecurityStatusBadge({ status }: { status: SecurityStatus }) {
  switch (status) {
    case "CLEAN":
      return (
        <span className="badge badge-positive" title="Security status: Clean">
          <ShieldCheck size={12} aria-hidden="true" />
          Security: CLEAN
        </span>
      );
    case "INJECTION_DETECTED":
      return (
        <span className="badge badge-warning" title="Security status: Prompt injection detected and stripped">
          <ShieldAlert size={12} aria-hidden="true" />
          Security: INJECTION_DETECTED
        </span>
      );
    case "QUARANTINED":
      return (
        <span className="badge badge-negative" title="Security status: Quarantined">
          <ShieldAlert size={12} aria-hidden="true" />
          Security: QUARANTINED
        </span>
      );
    case "BLOCKED":
    default:
      return (
        <span className="badge badge-negative" title="Security status: Blocked">
          <Ban size={12} aria-hidden="true" />
          Security: BLOCKED
        </span>
      );
  }
}

export function RunScopeBadge({ scope }: { scope: RunScope }) {
  if (scope === "SCENARIO") {
    return (
      <span className="badge badge-scenario" aria-label="Scope: Hypothetical Scenario">
        <Sparkles size={12} aria-hidden="true" />
        SCENARIO (HYPOTHETICAL)
      </span>
    );
  }
  return (
    <span className="badge badge-info" aria-label="Scope: Protected Baseline">
      <ShieldCheck size={12} aria-hidden="true" />
      BASELINE (VERIFIED)
    </span>
  );
}
