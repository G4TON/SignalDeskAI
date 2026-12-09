import {
  Activity,
  BarChart3,
  FileSearch,
  LogIn,
  LogOut,
  Radar,
  ShieldAlert,
  UserCheck,
} from "lucide-react";
import type { HealthResponse, ModelReliabilityResponse, UserPublic } from "../types/api";

export type ActiveSection = "SCANNER" | "SIGNALS" | "EVIDENCE";

interface HeaderProps {
  activeSection: ActiveSection;
  onSelectSection: (section: ActiveSection) => void;
  user: UserPublic | null;
  onOpenAuth: () => void;
  onLogout: () => void;
  health: HealthResponse | null;
  reliability: ModelReliabilityResponse | null;
  healthError: string | null;
}

export function Header({
  activeSection,
  onSelectSection,
  user,
  onOpenAuth,
  onLogout,
  health,
  reliability,
  healthError,
}: HeaderProps) {
  const signalsSuspended = Boolean(health?.signals_suspended || reliability?.signals_suspended);

  return (
    <header className="top-header">
      <div className="header-inner">
        <div className="brand-block">
          <div className="brand-mark" aria-hidden="true">
            <Activity size={18} />
          </div>
          <div>
            <h1 className="brand-title">SignalDesk AI</h1>
            <p className="brand-subtitle">
              Indian Equity Research &amp; Educational Paper-Trading Intelligence (NSE / BSE)
            </p>
          </div>
        </div>

        <div className="header-controls">
          {healthError ? (
            <span className="badge badge-negative" role="status">
              <ShieldAlert size={12} aria-hidden="true" />
              Backend Offline
            </span>
          ) : health ? (
            <span
              className={`badge ${health.database_ok ? "badge-positive" : "badge-warning"}`}
              role="status"
            >
              <Activity size={12} aria-hidden="true" />
              API {health.status.toUpperCase()} · {health.model_version}
            </span>
          ) : null}

          {signalsSuspended ? (
            <span className="badge badge-warning" role="status">
              <ShieldAlert size={12} aria-hidden="true" />
              Signals Suspended (Drift Guard)
            </span>
          ) : null}

          {user ? (
            <div className="row-wrap">
              <span className="badge badge-info">
                <UserCheck size={12} aria-hidden="true" />
                {user.full_name}
              </span>
              <button type="button" className="btn btn-sm" onClick={onLogout}>
                <LogOut size={13} aria-hidden="true" />
                Sign Out
              </button>
            </div>
          ) : (
            <button type="button" className="btn btn-sm" onClick={onOpenAuth}>
              <LogIn size={13} aria-hidden="true" />
              Sign In / Register
            </button>
          )}
        </div>
      </div>

      <nav className="nav-bar" aria-label="Primary Sections">
        <button
          type="button"
          className="nav-tab"
          aria-selected={activeSection === "SCANNER"}
          onClick={() => onSelectSection("SCANNER")}
        >
          <Radar size={15} aria-hidden="true" />
          <span>Find Best Opportunity</span>
        </button>

        <button
          type="button"
          className="nav-tab"
          aria-selected={activeSection === "SIGNALS"}
          onClick={() => onSelectSection("SIGNALS")}
        >
          <BarChart3 size={15} aria-hidden="true" />
          <span>Buy / Sell Signals</span>
        </button>

        <button
          type="button"
          className="nav-tab"
          aria-selected={activeSection === "EVIDENCE"}
          onClick={() => onSelectSection("EVIDENCE")}
        >
          <FileSearch size={15} aria-hidden="true" />
          <span>Research &amp; Evidence</span>
        </button>
      </nav>
    </header>
  );
}
