import { fireEvent, render, screen } from "@testing-library/react";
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

  it("does not submit on Enter while an IME composition is in progress", () => {
    const onSend = vi.fn();
    render(<MessageInput onSend={onSend} />);

    const textarea = screen.getByLabelText("Message");
    // Simulate composing Chinese via an IME: the Enter that confirms the
    // candidate must not send the message (it would clear the field mid-compose
    // and leave the committed text stranded).
    fireEvent.compositionStart(textarea);
    fireEvent.change(textarea, { target: { value: "你好" } });
    fireEvent.keyDown(textarea, { key: "Enter", isComposing: true });

    expect(onSend).not.toHaveBeenCalled();
    expect(textarea).toHaveValue("你好");

    // Once composition ends, a real Enter submits and clears the field.
    fireEvent.compositionEnd(textarea);
    fireEvent.keyDown(textarea, { key: "Enter" });

    expect(onSend).toHaveBeenCalledWith("你好");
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
