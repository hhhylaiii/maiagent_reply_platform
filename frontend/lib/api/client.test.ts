import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiFetch } from "@/lib/api/client";
import { getToken, setToken } from "@/lib/auth/token";
import { onUnauthorized } from "@/lib/auth/events";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

describe("apiFetch", () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("injects the auth token header when a token is stored", async () => {
    setToken("tok");
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(jsonResponse({ ok: true }));

    await apiFetch("/api/scenarios/");

    const headers = (fetchMock.mock.calls[0][1] as RequestInit).headers as Headers;
    expect(headers.get("Authorization")).toBe("Token tok");
  });

  it("omits the auth header when auth is disabled", async () => {
    setToken("tok");
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(jsonResponse({ token: "x" }));

    await apiFetch("/api/auth-token/", { method: "POST", body: {}, auth: false });

    const headers = (fetchMock.mock.calls[0][1] as RequestInit).headers as Headers;
    expect(headers.has("Authorization")).toBe(false);
  });

  it("returns the parsed JSON body on success", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse([{ slug: "default" }]),
    );

    const data = await apiFetch<{ slug: string }[]>("/api/scenarios/");
    expect(data).toEqual([{ slug: "default" }]);
  });

  it("raises ApiError carrying the DRF detail message", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({ detail: "Not found." }, 404),
    );

    await expect(apiFetch("/api/conversations/x/")).rejects.toMatchObject({
      status: 404,
      message: "Not found.",
    });
  });

  it("clears the stored token on a 401 response", async () => {
    setToken("tok");
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({ detail: "Invalid token." }, 401),
    );

    await expect(apiFetch("/api/scenarios/")).rejects.toBeInstanceOf(ApiError);
    expect(getToken()).toBeNull();
  });

  it("emits an unauthorized event on a 401 response", async () => {
    const listener = vi.fn();
    const unsubscribe = onUnauthorized(listener);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({ detail: "Invalid token." }, 401),
    );

    await expect(apiFetch("/api/scenarios/")).rejects.toBeInstanceOf(ApiError);
    expect(listener).toHaveBeenCalledTimes(1);
    unsubscribe();
  });

  it("attaches the original cause when a network failure is wrapped", async () => {
    const cause = new TypeError("offline");
    vi.spyOn(globalThis, "fetch").mockRejectedValue(cause);

    await expect(apiFetch("/api/scenarios/")).rejects.toMatchObject({
      status: 0,
      cause,
    });
  });

  it("wraps network failures in an ApiError", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("offline"));

    await expect(apiFetch("/api/scenarios/")).rejects.toMatchObject({
      status: 0,
    });
  });
});
