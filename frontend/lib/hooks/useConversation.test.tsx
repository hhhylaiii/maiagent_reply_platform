import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { isTerminal, useConversation } from "./useConversation";
import { getConversation } from "@/lib/api/conversations";
import type { Conversation } from "@/lib/api/types";
import { MAX_POLL_ATTEMPTS } from "@/lib/config";

// Tiny interval + small cap so the cap is reached quickly in real time.
vi.mock("@/lib/config", () => ({ POLL_INTERVAL_MS: 5, MAX_POLL_ATTEMPTS: 3 }));
vi.mock("@/lib/api/conversations", () => ({ getConversation: vi.fn() }));

const getMock = vi.mocked(getConversation);

function conversation(
  status: Conversation["status"],
  updatedAt: string,
): Conversation {
  return {
    id: "c1",
    scenario: null,
    status,
    messages: [],
    created_at: "2026-01-01T00:00:00Z",
    updated_at: updatedAt,
  };
}

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

describe("isTerminal", () => {
  it.each([
    ["completed", true],
    ["failed", true],
    ["pending", false],
    ["processing", false],
    [undefined, false],
  ] as const)("returns %s -> %s", (status, expected) => {
    expect(isTerminal(status)).toBe(expected);
  });
});

describe("useConversation", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("does not fetch while the id is null", () => {
    renderHook(() => useConversation(null), { wrapper });
    expect(getMock).not.toHaveBeenCalled();
  });

  it("stops polling once the conversation reaches a terminal status", async () => {
    getMock.mockResolvedValue(conversation("completed", "t0"));

    const { result } = renderHook(() => useConversation("c1"), { wrapper });

    await waitFor(() => expect(result.current.data?.status).toBe("completed"));
    const callsAfterComplete = getMock.mock.calls.length;
    // Give the interval a few windows to (not) fire again.
    await new Promise((resolve) => setTimeout(resolve, 40));
    expect(getMock.mock.calls.length).toBe(callsAfterComplete);
  });

  it("stops polling after the cap when the conversation never advances", async () => {
    getMock.mockResolvedValue(conversation("pending", "frozen"));

    const { result } = renderHook(() => useConversation("c1"), { wrapper });

    await waitFor(() => expect(result.current.fetchStatus).toBe("idle"));
    // Initial fetch + at most MAX_POLL_ATTEMPTS polls, then it gives up.
    expect(getMock.mock.calls.length).toBeLessThanOrEqual(MAX_POLL_ATTEMPTS + 1);
    expect(getMock.mock.calls.length).toBeGreaterThan(1);
  });

  it("resets the poll budget whenever the conversation advances", async () => {
    let n = 0;
    getMock.mockImplementation(async () => {
      n += 1;
      // Keep advancing (new updated_at) past the cap, then settle.
      if (n >= MAX_POLL_ATTEMPTS + 3) {
        return conversation("completed", `t${n}`);
      }
      return conversation("pending", `t${n}`);
    });

    const { result } = renderHook(() => useConversation("c1"), { wrapper });

    await waitFor(() => expect(result.current.data?.status).toBe("completed"));
    // Without the reset it would have stopped at MAX_POLL_ATTEMPTS + 1.
    expect(getMock.mock.calls.length).toBeGreaterThan(MAX_POLL_ATTEMPTS + 1);
  });

  it("flags a timeout only once polling gives up at the cap", async () => {
    getMock.mockResolvedValue(conversation("pending", "frozen"));

    const { result } = renderHook(() => useConversation("c1"), { wrapper });

    await waitFor(() => expect(result.current.timedOut).toBe(true));
    // The timeout is a genuine give-up, not a terminal state.
    expect(isTerminal(result.current.data?.status)).toBe(false);
  });

  it("never flags a timeout while replies keep arriving", async () => {
    let n = 0;
    getMock.mockImplementation(async () => {
      n += 1;
      // A healthy multi-poll reply: advances for a while, then completes. The
      // idle gaps between polls must not be mistaken for a give-up (the bug).
      if (n >= MAX_POLL_ATTEMPTS + 3) {
        return conversation("completed", `t${n}`);
      }
      return conversation("pending", `t${n}`);
    });

    const { result } = renderHook(() => useConversation("c1"), { wrapper });

    await waitFor(() => expect(result.current.data?.status).toBe("completed"));
    expect(result.current.timedOut).toBe(false);
  });
});
