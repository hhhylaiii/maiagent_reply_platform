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

  return (
    <label className="flex items-center gap-2 text-sm text-slate-600">
      <span>Scenario</span>
      <select
        aria-label="Scenario"
        value={value}
        disabled={disabled || isLoading}
        onChange={(event) => onChange(event.target.value)}
        className="rounded-lg border border-slate-300 px-2 py-1 text-sm focus:border-indigo-500 focus:outline-none disabled:bg-slate-100"
      >
        <option value="">Default</option>
        {scenarios?.map((scenario) => (
          <option key={scenario.slug} value={scenario.slug}>
            {scenario.name}
          </option>
        ))}
      </select>
      {isError && (
        <span className="text-xs text-amber-600">Could not load scenarios</span>
      )}
    </label>
  );
}
