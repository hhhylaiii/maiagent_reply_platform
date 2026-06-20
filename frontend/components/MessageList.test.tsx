import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MessageList } from "./MessageList";
import type { Message } from "@/lib/api/types";

function message(id: number, role: Message["role"], content: string): Message {
  return { id, role, content, metadata: {}, created_at: "2026-01-01T00:00:00Z" };
}

describe("MessageList", () => {
  it("shows an empty-state prompt when there are no messages and not thinking", () => {
    render(<MessageList messages={[]} />);
    expect(screen.getByText(/send a message to start/i)).toBeInTheDocument();
  });

  it("renders each message as a bubble tagged with its role", () => {
    render(
      <MessageList
        messages={[
          message(1, "user", "hi"),
          message(2, "assistant", "hello"),
        ]}
      />,
    );

    const bubbles = screen.getAllByTestId("message-bubble");
    expect(bubbles).toHaveLength(2);
    expect(bubbles[0]).toHaveAttribute("data-role", "user");
    expect(bubbles[1]).toHaveAttribute("data-role", "assistant");
    expect(screen.queryByText(/send a message to start/i)).not.toBeInTheDocument();
  });

  it("shows the thinking indicator while a reply is generating", () => {
    render(<MessageList messages={[message(1, "user", "hi")]} thinking />);
    expect(screen.getByTestId("thinking-indicator")).toBeInTheDocument();
  });
});
