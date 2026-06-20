/**
 * Lightweight auth event bus.
 *
 * The API client lives outside React, so when a request is rejected with 401 it
 * cannot navigate on its own. It emits an "unauthorized" event here; React
 * surfaces (e.g. the chat page) subscribe and route back to login. Guarded for
 * non-browser (SSR/test) environments.
 */
const UNAUTHORIZED_EVENT = "maiagent:unauthorized";

/** Signals that a request failed authentication and the token was cleared. */
export function emitUnauthorized(): void {
  if (typeof window === "undefined") {
    return;
  }
  window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
}

/** Subscribes to unauthorized events; returns an unsubscribe function. */
export function onUnauthorized(listener: () => void): () => void {
  if (typeof window === "undefined") {
    return () => {};
  }
  window.addEventListener(UNAUTHORIZED_EVENT, listener);
  return () => window.removeEventListener(UNAUTHORIZED_EVENT, listener);
}
