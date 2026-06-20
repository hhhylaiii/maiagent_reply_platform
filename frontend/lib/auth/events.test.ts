import { describe, expect, it, vi } from "vitest";

import { emitUnauthorized, onUnauthorized } from "./events";

describe("auth events", () => {
  it("notifies subscribers when an unauthorized event is emitted", () => {
    const listener = vi.fn();
    const unsubscribe = onUnauthorized(listener);

    emitUnauthorized();

    expect(listener).toHaveBeenCalledTimes(1);
    unsubscribe();
  });

  it("stops notifying after unsubscribe", () => {
    const listener = vi.fn();
    const unsubscribe = onUnauthorized(listener);

    unsubscribe();
    emitUnauthorized();

    expect(listener).not.toHaveBeenCalled();
  });
});
