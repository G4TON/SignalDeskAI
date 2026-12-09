import { useCallback, useEffect, useState } from "react";
import { ApiError, getStoredToken, setStoredToken, setUnauthorizedHandler } from "./api/client";
import { api } from "./api/endpoints";
import { AuthModal } from "./components/AuthModal";
import { ErrorBanner } from "./components/EmptyErrorState";
import { Header, type ActiveSection } from "./components/Header";
import { SectionEvidence } from "./components/SectionEvidence";
import { SectionScanner } from "./components/SectionScanner";
import { SectionSignals } from "./components/SectionSignals";
import type {
  HealthResponse,
  InstrumentOut,
  ModelReliabilityResponse,
  UserPublic,
} from "./types/api";

export function App() {
  const [activeSection, setActiveSection] = useState<ActiveSection>("SCANNER");
  const [instruments, setInstruments] = useState<InstrumentOut[]>([]);
  const [selectedInstrumentId, setSelectedInstrumentId] = useState<string>("");

  const [user, setUser] = useState<UserPublic | null>(null);
  const [showAuthModal, setShowAuthModal] = useState(false);

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [reliability, setReliability] = useState<ModelReliabilityResponse | null>(null);
  const [bootstrapError, setBootstrapError] = useState<string | null>(null);

  const loadBootstrap = useCallback(async () => {
    setBootstrapError(null);
    try {
      const [h, rel, insts] = await Promise.all([
        api.getHealth(),
        api.getReliability().catch(() => null),
        api.listInstruments(),
      ]);
      setHealth(h);
      setReliability(rel);
      setInstruments(insts);
      setSelectedInstrumentId((prev) => prev || insts[0]?.instrument_id || "");
    } catch (err) {
      setBootstrapError(
        err instanceof ApiError
          ? err.message
          : "SignalDesk AI backend is unreachable. Start the FastAPI server and retry.",
      );
    }
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setUser(null);
    });
    void loadBootstrap();

    if (getStoredToken()) {
      api
        .me()
        .then(setUser)
        .catch(() => {
          setStoredToken(null);
          setUser(null);
        });
    }
    return () => setUnauthorizedHandler(null);
  }, [loadBootstrap]);

  async function handleLogout() {
    try {
      await api.logout();
    } catch {
      // Clear local session regardless of transient network failure
    } finally {
      setStoredToken(null);
      setUser(null);
    }
  }

  function handleInspectSignals(instrumentId: string) {
    setSelectedInstrumentId(instrumentId);
    setActiveSection("SIGNALS");
  }

  function handleInspectEvidence(instrumentId: string) {
    setSelectedInstrumentId(instrumentId);
    setActiveSection("EVIDENCE");
  }

  return (
    <div className="app-shell">
      <Header
        activeSection={activeSection}
        onSelectSection={setActiveSection}
        user={user}
        onOpenAuth={() => setShowAuthModal(true)}
        onLogout={() => void handleLogout()}
        health={health}
        reliability={reliability}
        healthError={bootstrapError}
      />

      <main className="main-content">
        {bootstrapError ? (
          <ErrorBanner
            title="Backend Connection Unavailable"
            message={bootstrapError}
            onRetry={() => void loadBootstrap()}
          />
        ) : null}

        {activeSection === "SCANNER" ? (
          <SectionScanner
            instruments={instruments}
            onInspectSignals={handleInspectSignals}
            onInspectEvidence={handleInspectEvidence}
          />
        ) : null}

        {activeSection === "SIGNALS" ? (
          <SectionSignals
            instruments={instruments}
            selectedInstrumentId={selectedInstrumentId}
            onSelectInstrument={setSelectedInstrumentId}
            onInspectEvidence={handleInspectEvidence}
            user={user}
            onOpenAuth={() => setShowAuthModal(true)}
            reliability={reliability}
          />
        ) : null}

        {activeSection === "EVIDENCE" ? (
          <SectionEvidence
            instruments={instruments}
            selectedInstrumentId={selectedInstrumentId}
            onSelectInstrument={setSelectedInstrumentId}
            user={user}
            onOpenAuth={() => setShowAuthModal(true)}
            reliability={reliability}
            onRefreshReliability={() => {
              void api.getReliability().then(setReliability).catch(() => {});
            }}
          />
        ) : null}
      </main>

      <footer className="footer-bar">
        <div className="footer-inner">
          <span>
            Educational Stock Research &amp; Paper-Trading Intelligence Platform — Not SEBI
            investment advice. No real-money brokerage execution.
          </span>
          <span className="mono">
            {health
              ? `${health.model_version} · ${health.formula_version}`
              : "SignalDesk AI Frontend"}
          </span>
        </div>
      </footer>

      {showAuthModal ? (
        <AuthModal
          onClose={() => setShowAuthModal(false)}
          onAuthenticated={(u) => setUser(u)}
        />
      ) : null}
    </div>
  );
}

export default App;
