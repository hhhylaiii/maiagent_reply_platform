/**
 * Persists the DRF auth token in `localStorage`.
 *
 * Token-in-localStorage is convenient for a decoupled SPA but is readable by
 * any script on the page, so the app must avoid injecting untrusted HTML (React
 * escapes by default) and production must be served over HTTPS (issue #25 risk
 * note). All access is guarded for non-browser (SSR/test) environments.
 */
const TOKEN_STORAGE_KEY = "maiagent.authToken";

function getStorage(): Storage | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    return window.localStorage;
  } catch {
    // localStorage can throw in private-mode or sandboxed contexts.
    return null;
  }
}

export function getToken(): string | null {
  return getStorage()?.getItem(TOKEN_STORAGE_KEY) ?? null;
}

export function setToken(token: string): void {
  getStorage()?.setItem(TOKEN_STORAGE_KEY, token);
}

export function clearToken(): void {
  getStorage()?.removeItem(TOKEN_STORAGE_KEY);
}

export function isAuthenticated(): boolean {
  return getToken() !== null;
}
