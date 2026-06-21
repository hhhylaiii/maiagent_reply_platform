import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ConversationList } from "./ConversationList";
import { deleteConversation, listConversations } from "@/lib/api/conversations";
import type { ConversationSummary, Paginated } from "@/lib/api/types";
import { renderWithClient } from "@/test/test-utils";

vi.mock("@/lib/api/conversations", () => ({
  listConversations: vi.fn(),
  deleteConversation: vi.fn(),
}));

const listMock = vi.mocked(listConversations);
const deleteMock = vi.mocked(deleteConversation);

function summary(overrides: Partial<ConversationSummary> = {}): ConversationSummary {
  return {
    id: "c1",
    scenario: "support",
    status: "completed",
    title: "How do I reset my password?",
    last_message_preview: "Click the reset link in your email.",
    message_count: 2,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:05Z",
    ...overrides,
  };
}

function page(
  results: ConversationSummary[],
  next: string | null = null,
): Paginated<ConversationSummary> {
  return { count: results.length, next, previous: null, results };
}

describe("ConversationList", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders conversation titles from the list endpoint", async () => {
    listMock.mockResolvedValue(page([summary()]));

    renderWithClient(
      <ConversationList selectedId={null} onSelect={vi.fn()} />,
    );

    expect(
      await screen.findByText("How do I reset my password?"),
    ).toBeInTheDocument();
  });

  it("calls onSelect with the conversation id when an item is clicked", async () => {
    const onSelect = vi.fn();
    listMock.mockResolvedValue(page([summary({ id: "abc" })]));

    renderWithClient(
      <ConversationList selectedId={null} onSelect={onSelect} />,
    );

    await screen.findByText("How do I reset my password?");
    // Exact name targets the select button; the delete control's accessible
    // name ("Delete conversation: …") would otherwise also match a substring.
    await userEvent.click(
      screen.getByRole("button", { name: "How do I reset my password?" }),
    );

    expect(onSelect).toHaveBeenCalledWith("abc");
  });

  it("marks the selected conversation as current", async () => {
    listMock.mockResolvedValue(page([summary({ id: "abc" })]));

    renderWithClient(
      <ConversationList selectedId="abc" onSelect={vi.fn()} />,
    );

    const item = await screen.findByRole("button", {
      name: "How do I reset my password?",
    });
    expect(item).toHaveAttribute("aria-current", "true");
  });

  it("loads the next page when Load more is clicked", async () => {
    listMock
      .mockResolvedValueOnce(page([summary({ id: "p1", title: "First" })], "next-url"))
      .mockResolvedValueOnce(page([summary({ id: "p2", title: "Second" })]));

    renderWithClient(
      <ConversationList selectedId={null} onSelect={vi.fn()} />,
    );

    await screen.findByText("First");
    await userEvent.click(screen.getByRole("button", { name: /load more/i }));

    expect(await screen.findByText("Second")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: /load more/i })).not.toBeInTheDocument(),
    );
  });

  it("shows an empty state when there are no conversations", async () => {
    listMock.mockResolvedValue(page([]));

    renderWithClient(
      <ConversationList selectedId={null} onSelect={vi.fn()} />,
    );

    expect(await screen.findByText(/no conversations yet/i)).toBeInTheDocument();
  });

  describe("deletion", () => {
    afterEach(() => {
      vi.restoreAllMocks();
    });

    it("renders a delete control for each conversation", async () => {
      listMock.mockResolvedValue(page([summary()]));

      renderWithClient(
        <ConversationList selectedId={null} onSelect={vi.fn()} />,
      );

      expect(
        await screen.findByRole("button", { name: /delete conversation/i }),
      ).toBeInTheDocument();
    });

    it("deletes after confirmation and notifies onDeleted", async () => {
      vi.spyOn(window, "confirm").mockReturnValue(true);
      deleteMock.mockResolvedValue(undefined);
      const onDeleted = vi.fn();
      listMock.mockResolvedValue(page([summary({ id: "abc" })]));

      renderWithClient(
        <ConversationList
          selectedId={null}
          onSelect={vi.fn()}
          onDeleted={onDeleted}
        />,
      );

      await screen.findByText("How do I reset my password?");
      await userEvent.click(
        screen.getByRole("button", { name: /delete conversation/i }),
      );

      await waitFor(() => expect(deleteMock).toHaveBeenCalledWith("abc"));
      await waitFor(() => expect(onDeleted).toHaveBeenCalledWith("abc"));
    });

    it("does not delete when confirmation is cancelled", async () => {
      vi.spyOn(window, "confirm").mockReturnValue(false);
      listMock.mockResolvedValue(page([summary({ id: "abc" })]));

      renderWithClient(
        <ConversationList selectedId={null} onSelect={vi.fn()} />,
      );

      await screen.findByText("How do I reset my password?");
      await userEvent.click(
        screen.getByRole("button", { name: /delete conversation/i }),
      );

      expect(deleteMock).not.toHaveBeenCalled();
    });
  });
});
