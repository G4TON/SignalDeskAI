import { describe, expect, it, vi } from "vitest";
import { ApiError, apiRequest, getStoredToken, setStoredToken, setUnauthorizedHandler } from "../api/client";
import { api } from "../api/endpoints";

describe("API Client", () => {
  it("attaches Bearer token and Idempotency-Key when provided", async () => {
    setStoredToken("jwt-test-token");
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify([]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    await api.startScan(
      { forecast_horizon: "30D", universe_filter: "ALL" },
      "idem-123",
    );

    expect(fetchSpy).toHaveBeenCalledTimes(1);
    const [, init] = fetchSpy.mock.calls[0]!;
    const headers = init?.headers as Record<string, string>;
    expect(headers.Authorization).toBe("Bearer jwt-test-token");
    expect(headers["Idempotency-Key"]).toBe("idem-123");
  });

  it("normalizes backend ErrorResponse into ApiError", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          error: {
            code: "HTTP_400",
            message: "Confirmation challenge token has expired.",
          },
          request_id: "req-abc",
          timestamp_utc: "2026-12-09T15:00:00Z",
        }),
        { status: 400, headers: { "Content-Type": "application/json" } },
      ),
    );

    await expect(apiRequest("/api/v1/claims/1/confirm-complete", { method: "POST" })).rejects.toMatchObject({
      name: "ApiError",
      status: 400,
      code: "HTTP_400",
      message: "Confirmation challenge token has expired.",
      requestId: "req-abc",
    });
  });

  it("clears stored token and invokes unauthorized handler on 401", async () => {
    setStoredToken("expired-jwt");
    const onUnauth = vi.fn();
    setUnauthorizedHandler(onUnauth);

    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          error: { code: "HTTP_401", message: "Token revoked" },
          timestamp_utc: "2026-12-09T15:00:00Z",
        }),
        { status: 401, headers: { "Content-Type": "application/json" } },
      ),
    );

    await expect(api.me()).rejects.toBeInstanceOf(ApiError);
    expect(getStoredToken()).toBeNull();
    expect(onUnauth).toHaveBeenCalledTimes(1);
    setUnauthorizedHandler(null);
  });

  it("handles network failure as BACKEND_UNAVAILABLE without inventing data", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));

    await expect(api.getHealth()).rejects.toMatchObject({
      code: "BACKEND_UNAVAILABLE",
      isNetworkError: true,
    });
  });
});
