import "@testing-library/jest-dom/vitest";

import { afterEach } from "vitest";
import { cleanup } from "@testing-library/react";

/**
 * In-memory Web Storage implementation.
 *
 * The jsdom/Node 25 combination does not expose a fully functional
 * `localStorage` (its object is missing the Storage methods), so the app's
 * token store would have nothing to talk to. Installing a deterministic
 * polyfill keeps tests isolated and independent of environment quirks.
 */
class MemoryStorage implements Storage {
  private store = new Map<string, string>();

  get length(): number {
    return this.store.size;
  }

  clear(): void {
    this.store.clear();
  }

  getItem(key: string): string | null {
    return this.store.has(key) ? (this.store.get(key) as string) : null;
  }

  setItem(key: string, value: string): void {
    this.store.set(key, String(value));
  }

  removeItem(key: string): void {
    this.store.delete(key);
  }

  key(index: number): string | null {
    return Array.from(this.store.keys())[index] ?? null;
  }
}

const memoryStorage = new MemoryStorage();
for (const target of [window, globalThis]) {
  Object.defineProperty(target, "localStorage", {
    configurable: true,
    value: memoryStorage,
  });
}

// Unmount React trees and reset the store between tests so they stay isolated.
afterEach(() => {
  cleanup();
  window.localStorage.clear();
});
