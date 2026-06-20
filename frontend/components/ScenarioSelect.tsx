"use client";

import { useScenarios } from "@/lib/hooks/useScenarios";

interface ScenarioSelectProps {
  /** Selected scenario slug, or "" for the backend default. */
  value: string;
  onChange: (slug: string) => void;
  disabled?: boolean;
}

/**
 * Dropdown of active scenarios. The empty option leaves scenario selection to
 * the backend default (issue #25: selection is optional).
 */
export function ScenarioSelect({
  value,
  onChange,
  disabled = false,
}: ScenarioSelectProps) {
  const { data: scenarios, isLoading, isError } = useScenarios();

  // The empty option already represents the backend default, so hide the
  // server's own default scenario to avoid a duplicate "Default" entry.
  const selectable = scenarios?.filter((scenario) => !scenario.is_default);

  return (
    <label className="flex items-center gap-2 text-sm text-neutral-400">
      <span>Scenario</span>
      <select
        aria-label="Scenario"
        value={value}
        disabled={disabled || isLoading}
        onChange={(event) => onChange(event.target.value)}
        className="rounded-lg border border-neutral-800 bg-neutral-900 px-2 py-1 text-sm text-neutral-200 focus:border-neutral-500 focus:outline-none disabled:opacity-50"
      >
        <option value="">Default</option>
        {selectable?.map((scenario) => (
          <option key={scenario.slug} value={scenario.slug}>
            {scenario.name}
          </option>
        ))}
      </select>
      {isError && (
        <span className="text-xs text-amber-500">Could not load scenarios</span>
      )}
    </label>
  );
}
