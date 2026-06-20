import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ChatPanel } from "./ChatPanel";
import {
  createConversation,
  getConversation,
} from "@/lib/api/conversations";
import { listScenarios } from "@/lib/api/scenarios";
import type { Conversation } from "@/lib/api/types";
import { renderWithClient } from "@/test/test-utils";

// Speed up polling so the flow resolves within the test.
vi.mock("@/lib/config", () => ({
  API_BASE_URL: "",
  POLL_INTERVAL_MS: 10,
  MAX_POLL_ATTEMPTS: 40,
}));
vi.mock("@/lib/api/conversations");
vi.mock("@/lib/api/scenarios", () => ({ listScenarios: vi.fn() }));

const createMock = vi.mocked(createConversation);
const getMock = vi.mocked(getConversation);
const listScenariosMock = vi.mocked(listScenarios);

const userTurn = {
  id: 1,
  role: "user" as const,
  content: "hi",
  metadata: {},
  created_at: "2026-01-01T00:00:00Z",
};

function conversation(
  status: Conversation["status"],
  extra: Conversation["messages"] = [],
): Conversation {
  return {
    id: "c1",
    scenario: null,
    status,
    messages: [userTurn, ...extra],
    created_at: "2026-01-01T00:00:00Z",
    updated_at: `2026-01-01T00:00:0${status === "pending" ? "0" : "1"}Z`,
  };
}

describe("ChatPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listScenariosMock.mockResolvedValue([]);
  });

  it("sends a message, shows thinking, then renders the assistant reply", async () => {
    const user = userEvent.setup();
    createMock.mockResolvedValue(conversation("pending"));
    getMock.mockResolvedValue(
      conversation("completed", [
        {
          id: 2,
          role: "assistant",
          content: "Hello!",
          metadata: {},
          created_at: "2026-01-01T00:00:01Z",
        },
      ]),
    );

    renderWithClient(<ChatPanel onLogout={vi.fn()} />);

    await user.type(screen.getByLabelText("Message"), "hi");
    await user.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByText("hi")).toBeInTheDocument();
    expect(createMock).toHaveBeenCalledWith({ message: "hi", scenario: "" });

    expect(await screen.findByText("Hello!")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.queryByTestId("thinking-indicator")).not.toBeInTheDocument(),
    );
  });

  it("shows a friendly error when the reply fails", async () => {
    const user = userEvent.setup();
    createMock.mockResolvedValue(conversation("pending"));
    getMock.mockResolvedValue(conversation("failed"));

    renderWithClient(<ChatPanel onLogout={vi.fn()} />);

    await user.type(screen.getByLabelText("Message"), "hi");
    await user.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "something went wrong",
    );
  });
});
