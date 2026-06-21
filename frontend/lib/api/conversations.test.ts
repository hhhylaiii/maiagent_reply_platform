import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  addMessage,
  createConversation,
  deleteConversation,
  getConversation,
  listConversations,
} from "@/lib/api/conversations";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function lastCall() {
  const fetchMock = vi.mocked(globalThis.fetch);
  const [url, init] = fetchMock.mock.calls.at(-1) as [string, RequestInit];
  return {
    url,
    method: init.method,
    body: init.body ? JSON.parse(init.body as string) : undefined,
  };
}

describe("conversations API", () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse({ id: "c1" }));
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("omits scenario from the create payload when none is selected", async () => {
    await createConversation({ message: "hi" });

    const call = lastCall();
    expect(call.method).toBe("POST");
    expect(call.url).toContain("/api/conversations/");
    expect(call.body).toEqual({ message: "hi" });
  });

  it("includes scenario in the create payload when selected", async () => {
    await createConversation({ message: "hi", scenario: "support" });

    expect(lastCall().body).toEqual({ message: "hi", scenario: "support" });
  });

  it("posts a follow-up turn to the conversation messages endpoint", async () => {
    await addMessage("c1", "follow up");

    const call = lastCall();
    expect(call.method).toBe("POST");
    expect(call.url).toContain("/api/conversations/c1/messages/");
    expect(call.body).toEqual({ content: "follow up" });
  });

  it("fetches a conversation by id", async () => {
    await getConversation("c1");

    const call = lastCall();
    expect(call.url).toContain("/api/conversations/c1/");
    expect(call.body).toBeUndefined();
  });

  it("lists conversations without a page param for the first page", async () => {
    await listConversations(1);

    const call = lastCall();
    expect(call.method ?? "GET").toBe("GET");
    expect(call.url).toContain("/api/conversations/");
    expect(call.url).not.toContain("page=");
  });

  it("requests a specific page beyond the first", async () => {
    await listConversations(3);

    expect(lastCall().url).toContain("page=3");
  });

  it("issues a DELETE to the conversation detail endpoint", async () => {
    // 204 No Content carries no body; the wrapper returns null.
    vi.mocked(globalThis.fetch).mockResolvedValueOnce(
      new Response(null, { status: 204 }),
    );

    await deleteConversation("c1");

    const call = lastCall();
    expect(call.method).toBe("DELETE");
    expect(call.url).toContain("/api/conversations/c1/");
    expect(call.body).toBeUndefined();
  });
});
