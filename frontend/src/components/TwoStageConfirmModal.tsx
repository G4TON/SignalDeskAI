import { useEffect, useState } from "react";
import { AlertOctagon, ExternalLink, ShieldAlert, X } from "lucide-react";
import { ApiError } from "../api/client";
import { api } from "../api/endpoints";
import type { ConfirmCompleteResponse, ConfirmPrepareResponse } from "../types/api";
import { formatTimestampIst } from "../utils/format";
import { sanitizeDisplayText, sanitizeSafeUrl } from "../utils/security";
import { ErrorBanner, LoadingPanel } from "./EmptyErrorState";
import { FactualStatusBadge, FakeDisputeBadge } from "./StatusBadges";

interface TwoStageConfirmModalProps {
  claimId: string;
  onClose: () => void;
  onCompleted: (result: ConfirmCompleteResponse) => void;
}

export function TwoStageConfirmModal({
  claimId,
  onClose,
  onCompleted,
}: TwoStageConfirmModalProps) {
  const [stage, setStage] = useState<1 | 2>(1);
  const [prep, setPrep] = useState<ConfirmPrepareResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<{ message: string; code?: string } | null>(null);
  const [explicitAck, setExplicitAck] = useState(false);
  const [userConfidence, setUserConfidence] = useState(0.5);

  async function loadStage1() {
    setLoading(true);
    setError(null);
    try {
      const res = await api.confirmPrepare(claimId);
      setPrep(res);
      setStage(1);
    } catch (err) {
      if (err instanceof ApiError) {
        setError({ message: err.message, code: err.code });
      } else {
        setError({ message: "Unable to initiate confirmation workflow." });
      }
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadStage1();
  }, [claimId]);

  async function handleComplete(proceedHypothetically: boolean) {
    if (!prep) return;
    setSubmitting(true);
    setError(null);
    try {
      const res = await api.confirmComplete(claimId, {
        challenge_token: prep.challenge_token,
        evidence_version: prep.evidence_version,
        proceed_hypothetically: proceedHypothetically,
        explicit_acknowledgement: proceedHypothetically ? explicitAck : true,
        user_confidence: userConfidence,
      });
      onCompleted(res);
    } catch (err) {
      if (err instanceof ApiError) {
        setError({ message: err.message, code: err.code });
      } else {
        setError({ message: "Confirmation could not be verified by backend." });
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="two-stage-title"
    >
      <div className="modal-dialog">
        <div className="split-row">
          <div className="row-wrap">
            <AlertOctagon size={20} className="text-negative" aria-hidden="true" />
            <h2 id="two-stage-title" className="section-title">
              {stage === 1
                ? "Stage 1 Warning — Contradicted or Disputed Claim"
                : "Stage 2 Final Confirmation — Hypothetical Scenario Only"}
            </h2>
          </div>
          <button
            type="button"
            className="btn btn-sm"
            onClick={onClose}
            aria-label="Close confirmation dialog"
          >
            <X size={14} aria-hidden="true" />
          </button>
        </div>

        {loading ? (
          <LoadingPanel label="Fetching fresh backend evidence and single-use challenge..." />
        ) : error && !prep ? (
          <ErrorBanner
            title="Confirmation Preparation Failed"
            message={error.message}
            code={error.code}
            onRetry={loadStage1}
          />
        ) : prep ? (
          <>
            {error ? (
              <ErrorBanner
                title="Backend Rejected Confirmation"
                message={error.message}
                code={error.code}
              />
            ) : null}

            <div className="row-wrap">
              <FactualStatusBadge status={prep.factual_status} />
              <FakeDisputeBadge status={prep.fake_dispute_status} />
              <span className="badge badge-neutral mono">
                Evidence v{prep.evidence_version}
              </span>
            </div>

            {prep.fake_dispute_status === "OFFICIALLY_DENIED" ? (
              <div className="banner banner-warning small">
                <ShieldAlert size={16} className="text-warning" aria-hidden="true" />
                <span>
                  Note: An official company denial is recorded, which by itself does not
                  automatically establish conclusive falsity unless independent evidence proves it.
                </span>
              </div>
            ) : null}

            {stage === 1 ? (
              <div className="stack-md">
                <div className="banner banner-danger">
                  <div className="stack-sm">
                    <strong>Warning: Contradicted / Disputed Information</strong>
                    <div className="small">
                      {sanitizeDisplayText(prep.contradiction_or_falsity_reason)}
                    </div>
                    <div className="small muted">{sanitizeDisplayText(prep.disclaimer)}</div>
                  </div>
                </div>

                <div className="panel-elevated stack-sm">
                  <div className="small muted">Original Claim</div>
                  <div>{sanitizeDisplayText(prep.original_claim_text)}</div>
                </div>

                <div className="stack-sm">
                  <strong className="small">
                    Supporting / Contradicting Evidence ({prep.original_evidence.length})
                  </strong>
                  {prep.original_evidence.length === 0 ? (
                    <div className="small muted">No attached evidence passages found.</div>
                  ) : (
                    prep.original_evidence.map((ev) => {
                      const safeHref = sanitizeSafeUrl(ev.source_url);
                      return (
                        <div key={ev.evidence_id} className="panel-elevated stack-sm small">
                          <div className="split-row">
                            <strong>{sanitizeDisplayText(ev.publisher_identity)}</strong>
                            <span className="badge badge-neutral">{ev.stance}</span>
                          </div>
                          <div>&ldquo;{sanitizeDisplayText(ev.exact_passage)}&rdquo;</div>
                          <div className="split-row muted">
                            <span>Published: {formatTimestampIst(ev.published_at)}</span>
                            {safeHref ? (
                              <a href={safeHref} target="_blank" rel="noopener noreferrer">
                                Original Evidence <ExternalLink size={11} aria-hidden="true" />
                              </a>
                            ) : (
                              <span>Source URL unavailable or unsafe</span>
                            )}
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>

                <div className="small muted mono">
                  Challenge expires: {formatTimestampIst(prep.challenge_expires_at)}
                </div>

                <div className="split-row">
                  <button
                    type="button"
                    className="btn"
                    disabled={submitting}
                    onClick={() => void handleComplete(false)}
                  >
                    Don&apos;t use this information
                  </button>
                  <button
                    type="button"
                    className="btn btn-warning"
                    disabled={submitting}
                    onClick={() => {
                      setError(null);
                      setExplicitAck(false);
                      setStage(2);
                    }}
                  >
                    Continue anyway as a hypothetical
                  </button>
                </div>
              </div>
            ) : (
              <div className="stack-md">
                <div className="banner banner-danger">
                  <div className="stack-sm">
                    <strong>Final Warning — Explicit Acknowledgement Required</strong>
                    <p className="small" style={{ margin: 0 }}>
                      This claim has been contradicted or identified as false/disputed (
                      {prep.factual_status} / {prep.fake_dispute_status}). It will NEVER enter
                      protected Baseline forecasts or scanner rankings, and can ONLY be explored
                      hypothetically inside an isolated Scenario.
                    </p>
                  </div>
                </div>

                <div className="field">
                  <label htmlFor="stage2-confidence">
                    Your Hypothetical Confidence Weight ({Math.round(userConfidence * 100)}%) —
                    tracked separately from independent evidence confidence
                  </label>
                  <input
                    id="stage2-confidence"
                    type="range"
                    min="0"
                    max="1"
                    step="0.05"
                    value={userConfidence}
                    onChange={(e) => setUserConfidence(Number(e.target.value))}
                  />
                </div>

                <label className="row-wrap" style={{ cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={explicitAck}
                    onChange={(e) => setExplicitAck(e.target.checked)}
                  />
                  <span className="small">
                    I explicitly acknowledge that this information has been contradicted or
                    identified as false/disputed, and I am requesting authorization from the
                    backend solely for isolated hypothetical Scenario testing.
                  </span>
                </label>

                <div className="split-row">
                  <button
                    type="button"
                    className="btn"
                    disabled={submitting}
                    onClick={() => setStage(1)}
                  >
                    Back to Evidence
                  </button>
                  <div className="row-wrap">
                    <button
                      type="button"
                      className="btn"
                      disabled={submitting}
                      onClick={() => void handleComplete(false)}
                    >
                      Discard Instead
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger"
                      disabled={submitting || !explicitAck}
                      onClick={() => void handleComplete(true)}
                    >
                      {submitting
                        ? "Verifying with Backend..."
                        : "Confirm Second Stage & Authorize Hypothetical Use"}
                    </button>
                  </div>
                </div>
              </div>
            )}
          </>
        ) : null}
      </div>
    </div>
  );
}
