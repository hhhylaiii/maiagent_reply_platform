import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LoginForm } from "./LoginForm";
import { ApiError } from "@/lib/api/client";
import { login } from "@/lib/api/auth";
import { getToken } from "@/lib/auth/token";

vi.mock("@/lib/api/auth", () => ({ login: vi.fn() }));

const loginMock = vi.mocked(login);

describe("LoginForm", () => {
  beforeEach(() => {
    window.localStorage.clear();
    loginMock.mockReset();
  });

  async function fillAndSubmit() {
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Email"), "user@example.com");
    await user.type(screen.getByLabelText("Password"), "secret");
    await user.click(screen.getByRole("button", { name: /sign in/i }));
  }

  it("stores the token and notifies on success", async () => {
    loginMock.mockResolvedValue("tok-123");
    const onAuthenticated = vi.fn();
    render(<LoginForm onAuthenticated={onAuthenticated} />);

    await fillAndSubmit();

    expect(loginMock).toHaveBeenCalledWith("user@example.com", "secret");
    expect(getToken()).toBe("tok-123");
    expect(onAuthenticated).toHaveBeenCalledOnce();
  });

  it("shows a friendly error for rejected credentials", async () => {
    loginMock.mockRejectedValue(new ApiError(400, "non_field_errors"));
    const onAuthenticated = vi.fn();
    render(<LoginForm onAuthenticated={onAuthenticated} />);

    await fillAndSubmit();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Invalid email or password.",
    );
    expect(onAuthenticated).not.toHaveBeenCalled();
    expect(getToken()).toBeNull();
  });

  it("shows a generic error for unexpected failures", async () => {
    loginMock.mockRejectedValue(new ApiError(500, "boom"));
    render(<LoginForm onAuthenticated={vi.fn()} />);

    await fillAndSubmit();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Sign-in failed. Please try again.",
    );
  });
});
