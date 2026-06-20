/**
 * Runtime configuration derived from public environment variables.
 *
 * `NEXT_PUBLIC_API_BASE_URL` points at the Django REST API. A trailing slash is
 * stripped so callers can safely join `/api/...` paths.
 */
const RAW_API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export const API_BASE_URL = RAW_API_BASE_URL.replace(/\/+$/, "");

/** Polling cadence (ms) while a conversation reply is still being generated. */
export const POLL_INTERVAL_MS = 1500;

/**
 * Upper bound on poll attempts before the UI gives up, so a stuck reply never
 * hammers the backend indefinitely (issue #25 risk note). At the cadence above
 * this caps polling at roughly a minute.
 */
export const MAX_POLL_ATTEMPTS = 40;
