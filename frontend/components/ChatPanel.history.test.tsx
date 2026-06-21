import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ChatPanel } from "./ChatPanel";
import {
  createConversation,
  getConversation,
  listConversations,
} from "@/lib/api/conversations";
import { listScenarios } from "@/lib/api/scenarios";
import type {
  Conversation,
  ConversationSummary,
  Paginated,
} from "@/lib/api/types";
import { renderWithClient } from "@/test/test-utils";

vi.mock("@/lib/config", () => ({
  API_BASE_URL: "",
  POLL_INTERVAL_MS: 10,
  MAX_POLL_ATTEMPTS: 40,
}));
vi.mock("@/lib/api/conversations", () => ({
  createConversation: vi.fn(),
  addMessage: vi.fn(),
  getConversation: vi.fn(),
  listConversations: vi.fn(),
}));
vi.mock("@/lib/api/scenarios", () => ({ listScenarios: vi.fn() }));

const listMock = vi.mocked(listConversations);
const getMock = vi.mocked(getConversation);
const createMock = vi.mocked(createConversation);
const listScenariosMock = vi.mocked(listScenarios);

const pastSummary: ConversationSummary = {
  id: "old",
  scenario: "support",
  status: "completed",
  title: "Past question",
  last_message_preview: "Past answer",
  message_count: 2,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:05Z",
};

const pastConversation: Conversation = {
  id: "old",
  scenario: "support",
  status: "completed",
  messages: [
    {
      id: 1,
      role: "user",
      content: "Past question",
      metadata: {},
      created_at: "2026-01-01T00:00:00Z",
    },
    {
      id: 2,
      role: "assistant",
      content: "Reopened transcript reply",
      metadata: {},
      created_at: "2026-01-01T00:00:05Z",
    },
  ],
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:05Z",
};

function page(
  results: ConversationSummary[],
): Paginated<ConversationSummary> {
  return { count: results.length, next: null, previous: null, results };
}

describe("ChatPanel conversation history", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listScenariosMock.mockResolvedValue([]);
    listMock.mockResolvedValue(page([pastSummary]));
    getMock.mockResolvedValue(pastConversation);
  });

  it("reopens a past conversation from the sidebar", async () => {
    const user = userEvent.setup();
    renderWithClient(<ChatPanel onLogout={vi.fn()} />);

    // The past conversation shows up in the sidebar. Exact name targets the
    // select button (the delete control reads "Delete conversation: …").
    const sidebarItem = await screen.findByRole("button", {
      name: "Past question",
    });
    await user.click(sidebarItem);

    // Its full transcript loads into the main panel.
    expect(await screen.findByText("Reopened transcript reply")).toBeInTheDocument();
    expect(getMock).toHaveBeenCalledWith("old");
  });

  it("keeps prior conversations in the sidebar after New chat", async () => {
    const user = userEvent.setup();
    renderWithClient(<ChatPanel onLogout={vi.fn()} />);

    // Open the past conversation so New chat becomes enabled.
    await user.click(
      await screen.findByRole("button", { name: "Past question" }),
    );
    await screen.findByText("Reopened transcript reply");

    await user.click(screen.getByRole("button", { name: /\+ New chat/i }));

    // The transcript clears, but history is not discarded — the prior
    // conversation is still listed in the sidebar (issue #36).
    await waitFor(() =>
      expect(screen.queryByText("Reopened transcript reply")).not.toBeInTheDocument(),
    );
    expect(
      screen.getByRole("button", { name: "Past question" }),
    ).toBeInTheDocument();
  });
});
