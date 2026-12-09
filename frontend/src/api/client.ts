import type { ErrorResponse } from "../types/api";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details?: Record<string, unknown> | null;
  readonly requestId?: string | null;
  readonly isNetworkError: boolean;

  constructor(params: {
    message: string;
    status: number;
    code: string;
    details?: Record<string, unknown> | null;
    requestId?: string | null;
    isNetworkError?: boolean;
  }) {
    super(params.message);
    this.name = "ApiError";
    this.status = params.status;
    this.code = params.code;
    this.details = params.details;
    this.requestId = params.requestId;
    this.isNetworkError = Boolean(params.isNetworkError);
  }
}

const TOKEN_STORAGE_KEY = "signaldesk_access_token";

let onUnauthorizedCallback: (() => void) | null = null;

export function setUnauthorizedHandler(cb: (() => void) | null): void {
  onUnauthorizedCallback = cb;
}

export function getStoredToken(): string | null {
  try {
    return window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (token) {
      window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage errors in restricted browser modes
  }
}

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL as string | undefined;
  if (!configured) return "";
  return configured.replace(/\/+$/, "");
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  body?: unknown;
  headers?: Record<string, string>;
  timeoutMs?: number;
  signal?: AbortSignal;
  requiresAuth?: boolean;
}

export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const {
    method = "GET",
    body,
    headers = {},
    timeoutMs = 20_000,
    signal,
  } = options;

  const token = getStoredToken();
  const reqHeaders: Record<string, string> = {
    Accept: "application/json",
    ...headers,
  };
  if (body !== undefined) {
    reqHeaders["Content-Type"] = "application/json";
  }
  if (token) {
    reqHeaders.Authorization = `Bearer ${token}`;
  }

  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  if (signal) {
    if (signal.aborted) {
      controller.abort();
    } else {
      signal.addEventListener("abort", () => controller.abort(), { once: true });
    }
  }

  const url = `${getApiBaseUrl()}${path}`;
  try {
    const response = await fetch(url, {
      method,
      headers: reqHeaders,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });

    if (response.status === 204) {
      return undefined as T;
    }

    const text = await response.text();
    let parsed: unknown = null;
    if (text) {
      try {
        parsed = JSON.parse(text);
      } catch {
        parsed = null;
      }
    }

    if (!response.ok) {
      if (response.status === 401 && token) {
        setStoredToken(null);
        onUnauthorizedCallback?.();
      }

      const errPayload = parsed as Partial<ErrorResponse> | null;
      const code = errPayload?.error?.code ?? `HTTP_${response.status}`;
      const message =
        errPayload?.error?.message ??
        (response.status === 503
          ? "Backend service or data provider is temporarily unavailable."
          : `Request failed with status ${response.status}.`);

      throw new ApiError({
        status: response.status,
        code,
        message,
        details: errPayload?.error?.details ?? null,
        requestId: errPayload?.request_id ?? null,
      });
    }

    return parsed as T;
  } catch (err) {
    if (err instanceof ApiError) {
      throw err;
    }
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiError({
        status: 0,
        code: "REQUEST_TIMEOUT",
        message: "Request timed out while waiting for the SignalDesk backend.",
        isNetworkError: true,
      });
    }
    throw new ApiError({
      status: 0,
      code: "BACKEND_UNAVAILABLE",
      message:
        "Unable to reach the SignalDesk backend API. Verify the backend server is running and reachable.",
      isNetworkError: true,
    });
  } finally {
    window.clearTimeout(timer);
  }
}
