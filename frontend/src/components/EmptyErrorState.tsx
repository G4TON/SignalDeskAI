import { AlertTriangle, Info, Loader2, RefreshCw } from "lucide-react";

interface ErrorBannerProps {
  title?: string;
  message: string;
  code?: string;
  requestId?: string | null;
  onRetry?: () => void;
}

export function ErrorBanner({
  title = "Action could not be completed",
  message,
  code,
  requestId,
  onRetry,
}: ErrorBannerProps) {
  return (
    <div className="banner banner-danger" role="alert" aria-live="assertive">
      <AlertTriangle size={18} className="text-negative" aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
      <div className="stack-sm" style={{ flex: 1 }}>
        <div className="split-row">
          <strong>{title}</strong>
          {code ? <span className="badge badge-neutral mono">{code}</span> : null}
        </div>
        <div>{message}</div>
        {requestId ? (
          <div className="small muted mono">Request ID: {requestId}</div>
        ) : null}
        {onRetry ? (
          <div>
            <button type="button" className="btn btn-sm" onClick={onRetry}>
              <RefreshCw size={13} aria-hidden="true" />
              Retry
            </button>
          </div>
        ) : null}
      </div>
    </div>
  );
}

export function LoadingPanel({ label = "Loading live backend data..." }: { label?: string }) {
  return (
    <div className="panel row-wrap" role="status" aria-live="polite">
      <Loader2 size={18} aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export function EmptyStatePanel({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="panel-elevated stack-sm" role="status">
      <div className="row-wrap">
        <Info size={16} className="muted" aria-hidden="true" />
        <strong>{title}</strong>
      </div>
      <p className="muted" style={{ margin: 0 }}>
        {description}
      </p>
      {action ? <div>{action}</div> : null}
    </div>
  );
}
