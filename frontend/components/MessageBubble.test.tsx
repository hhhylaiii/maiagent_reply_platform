import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MessageBubble } from "./MessageBubble";

describe("MessageBubble", () => {
  it("renders the message content", () => {
    render(<MessageBubble role="assistant" content="Hello there" />);
    expect(screen.getByText("Hello there")).toBeInTheDocument();
  });

  it("tags the bubble with its role for alignment/styling", () => {
    render(<MessageBubble role="user" content="Hi" />);
    expect(screen.getByTestId("message-bubble")).toHaveAttribute(
      "data-role",
      "user",
    );
  });
});
