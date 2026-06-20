import { useQuery } from "@tanstack/react-query";

import { listScenarios } from "@/lib/api/scenarios";
import type { Scenario } from "@/lib/api/types";

/** Loads the active scenarios for the selector. */
export function useScenarios() {
  return useQuery<Scenario[]>({
    queryKey: ["scenarios"],
    queryFn: () => listScenarios(),
    staleTime: 5 * 60 * 1000,
  });
}
