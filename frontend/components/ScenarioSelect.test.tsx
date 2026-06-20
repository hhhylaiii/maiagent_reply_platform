import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ScenarioSelect } from "./ScenarioSelect";
import { listScenarios } from "@/lib/api/scenarios";
import type { Scenario } from "@/lib/api/types";
import { renderWithClient } from "@/test/test-utils";

vi.mock("@/lib/api/scenarios", () => ({ listScenarios: vi.fn() }));

const listScenariosMock = vi.mocked(listScenarios);

function scenario(slug: string, name: string): Scenario {
  return {
    slug,
    name,
    description: "",
    config: {},
    is_default: slug === "default",
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  };
}

describe("ScenarioSelect", () => {
  beforeEach(() => {
    listScenariosMock.mockReset();
  });

  it("renders the default option plus fetched scenarios", async () => {
    listScenariosMock.mockResolvedValue([
      scenario("general", "General"),
      scenario("support", "Customer support"),
    ]);

    renderWithClient(
      <ScenarioSelect value="" onChange={vi.fn()} />,
    );

    expect(
      await screen.findByRole("option", { name: "Customer support" }),
    ).toBeInTheDocument();
    // The built-in empty option leaves selection to the backend default.
    expect(screen.getByRole("option", { name: "Default" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "General" })).toBeInTheDocument();
  });

  it("hides the backend default scenario to avoid a duplicate option", async () => {
    listScenariosMock.mockResolvedValue([
      scenario("default", "Default"),
      scenario("support", "Customer support"),
    ]);

    renderWithClient(<ScenarioSelect value="" onChange={vi.fn()} />);
    await screen.findByRole("option", { name: "Customer support" });

    // Only the built-in empty option should carry the "Default" label.
    expect(screen.getAllByRole("option", { name: "Default" })).toHaveLength(1);
  });

  it("reports the chosen scenario slug", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    listScenariosMock.mockResolvedValue([scenario("support", "Customer support")]);

    renderWithClient(<ScenarioSelect value="" onChange={onChange} />);
    await screen.findByRole("option", { name: "Customer support" });

    await user.selectOptions(screen.getByLabelText("Scenario"), "support");
    expect(onChange).toHaveBeenCalledWith("support");
  });
});
