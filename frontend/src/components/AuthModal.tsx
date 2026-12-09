import { useState, type FormEvent } from "react";
import { X } from "lucide-react";
import { ApiError, setStoredToken } from "../api/client";
import { api } from "../api/endpoints";
import type { UserPublic } from "../types/api";
import { ErrorBanner } from "./EmptyErrorState";

interface AuthModalProps {
  onClose: () => void;
  onAuthenticated: (user: UserPublic) => void;
}

export function AuthModal({ onClose, onAuthenticated }: AuthModalProps) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res =
        mode === "login"
          ? await api.login({ email: email.trim(), password })
          : await api.register({
              email: email.trim(),
              password,
              full_name: fullName.trim(),
            });
      setStoredToken(res.access_token);
      onAuthenticated(res.user);
      onClose();
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Authentication failed.");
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
      aria-labelledby="auth-modal-title"
    >
      <div className="modal-dialog" style={{ maxWidth: 440 }}>
        <div className="split-row">
          <h2 id="auth-modal-title" className="section-title">
            {mode === "login" ? "Sign In to SignalDesk AI" : "Create Account"}
          </h2>
          <button
            type="button"
            className="btn btn-sm"
            onClick={onClose}
            aria-label="Close authentication modal"
          >
            <X size={14} aria-hidden="true" />
          </button>
        </div>

        <p className="small muted" style={{ margin: 0 }}>
          Sign in to submit claims, run isolated hypothetical scenarios, complete two-stage
          confirmations, and practice simulated paper trading.
        </p>

        <div className="row-wrap">
          <button
            type="button"
            className={`btn btn-sm ${mode === "login" ? "btn-primary" : ""}`}
            onClick={() => {
              setMode("login");
              setError(null);
            }}
          >
            Sign In
          </button>
          <button
            type="button"
            className={`btn btn-sm ${mode === "register" ? "btn-primary" : ""}`}
            onClick={() => {
              setMode("register");
              setError(null);
            }}
          >
            Register
          </button>
        </div>

        {error ? <ErrorBanner title="Authentication Error" message={error} /> : null}

        <form className="stack-md" onSubmit={handleSubmit}>
          {mode === "register" ? (
            <div className="field">
              <label htmlFor="auth-full-name">Full Name</label>
              <input
                id="auth-full-name"
                className="input"
                type="text"
                required
                minLength={1}
                maxLength={120}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Aryan Sharma"
              />
            </div>
          ) : null}

          <div className="field">
            <label htmlFor="auth-email">Email</label>
            <input
              id="auth-email"
              className="input"
              type="email"
              required
              minLength={5}
              maxLength={254}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="investor@example.com"
            />
          </div>

          <div className="field">
            <label htmlFor="auth-password">Password (min 8 characters)</label>
            <input
              id="auth-password"
              className="input"
              type="password"
              required
              minLength={8}
              maxLength={128}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>

          <div className="split-row">
            <button type="button" className="btn" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting
                ? "Please wait..."
                : mode === "login"
                  ? "Sign In"
                  : "Create Account"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
