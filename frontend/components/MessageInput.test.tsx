import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { MessageInput } from "./MessageInput";

describe("MessageInput", () => {
  it("disables the send button until there is non-whitespace text", async () => {
    const user = userEvent.setup();
    render(<MessageInput onSend={vi.fn()} />);

    const button = screen.getByRole("button", { name: "Send" });
    expect(button).toBeDisabled();

    await user.type(screen.getByLabelText("Message"), "   ");
    expect(button).toBeDisabled();

    await user.type(screen.getByLabelText("Message"), "hi");
    expect(button).toBeEnabled();
  });

  it("sends the trimmed text and clears the field", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    render(<MessageInput onSend={onSend} />);

    const textarea = screen.getByLabelText("Message");
    await user.type(textarea, "  hello world  ");
    await user.click(screen.getByRole("button", { name: "Send" }));

    expect(onSend).toHaveBeenCalledWith("hello world");
    expect(textarea).toHaveValue("");
  });

  it("submits on Enter but not when disabled", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    const { rerender } = render(<MessageInput onSend={onSend} />);

    await user.type(screen.getByLabelText("Message"), "ping{Enter}");
    expect(onSend).toHaveBeenCalledWith("ping");

    onSend.mockClear();
    rerender(<MessageInput onSend={onSend} disabled />);
    await user.type(screen.getByLabelText("Message"), "again{Enter}");
    expect(onSend).not.toHaveBeenCalled();
  });
});
