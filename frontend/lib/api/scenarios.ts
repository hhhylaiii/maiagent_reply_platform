import { apiFetch } from "@/lib/api/client";
import type { Scenario } from "@/lib/api/types";

/** Lists active scenarios for the scenario selector. Returns a plain array. */
export async function listScenarios(): Promise<Scenario[]> {
  return apiFetch<Scenario[]>("/api/scenarios/");
}
