import { API_BASE_URL } from "@/lib/config";
import { clearToken, getToken } from "@/lib/auth/token";
import { emitUnauthorized } from "@/lib/auth/events";

/**
 * Error raised for non-2xx API responses. Carries the HTTP status and a
 * human-readable message.
 *
 * `message` is a best-effort summary and may echo backend text, so UI callers
 * must NOT render it verbatim — show their own friendly copy and switch on
 * `status` (see LoginForm / ChatPanel). This keeps internal detail from leaking
 * to end users (FR-014).
 */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string, options?: ErrorOptions) {
    super(message, options);
    this.name = "ApiError";
    this.status = status;
  }
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  /** When false, the Authorization header is omitted (e.g. for login). */
  auth?: boolean;
  signal?: AbortSignal;
}

function buildHeaders(options: RequestOptions): Headers {
  const headers = new Headers({ Accept: "application/json" });
  if (options.body !== undefined) {
    headers.set("Content-Type", "application/json");
  }
  if (options.auth !== false) {
    const token = getToken();
    if (token) {
      headers.set("Authorization", `Token ${token}`);
    }
  }
  return headers;
}

/** Best-effort extraction of a readable message from a DRF error payload. */
function extractMessage(payload: unknown, fallback: string): string {
  if (typeof payload === "string" && payload.trim()) {
    return payload;
  }
  if (payload && typeof payload === "object") {
    const record = payload as Record<string, unknown>;
    const detail = record.detail;
    if (typeof detail === "string") {
      return detail;
    }
    // Field errors arrive as { field: ["message", ...] }; surface the first.
    for (const value of Object.values(record)) {
      if (typeof value === "string") {
        return value;
      }
      if (Array.isArray(value) && typeof value[0] === "string") {
        return value[0];
      }
    }
  }
  return fallback;
}

/**
 * Thin fetch wrapper that injects the token, serializes JSON bodies, and maps
 * failures to `ApiError`. A 401 clears the stored token so the app can route
 * back to login.
 */
export async function apiFetch<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: options.method ?? "GET",
      headers: buildHeaders(options),
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    });
  } catch (cause) {
    throw new ApiError(
      0,
      "Unable to reach the server. Check your connection.",
      { cause },
    );
  }

  if (response.status === 401) {
    // The token is invalid/expired; drop it and let the app route to login.
    clearToken();
    emitUnauthorized();
  }

  const isJson = response.headers
    .get("content-type")
    ?.includes("application/json");
  const payload = isJson ? await response.json().catch(() => null) : null;

  if (!response.ok) {
    throw new ApiError(
      response.status,
      extractMessage(payload, `Request failed (${response.status}).`),
    );
  }

  return payload as T;
}
