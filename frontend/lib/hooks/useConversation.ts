import { useRef } from "react";
import { useQuery } from "@tanstack/react-query";

import { getConversation } from "@/lib/api/conversations";
import type { Conversation, ConversationStatus } from "@/lib/api/types";
import { MAX_POLL_ATTEMPTS, POLL_INTERVAL_MS } from "@/lib/config";

const TERMINAL_STATUSES: ReadonlySet<ConversationStatus> = new Set([
  "completed",
  "failed",
]);

export function isTerminal(status: ConversationStatus | undefined): boolean {
  return status !== undefined && TERMINAL_STATUSES.has(status);
}

/**
 * Polls a conversation until it reaches a terminal status (`completed` /
 * `failed`) or the poll cap is hit, whichever comes first. Disabled until an
 * `id` is provided.
 *
 * The cap counts fetches since the conversation last advanced server-side
 * (`updated_at`), so each new user turn gets a fresh budget instead of the cap
 * accumulating across a long multi-turn chat.
 */
export function useConversation(id: string | null) {
  const baselineRef = useRef(0);
  const lastUpdatedRef = useRef<string | null>(null);

  return useQuery<Conversation>({
    queryKey: ["conversation", id],
    queryFn: () => getConversation(id as string),
    enabled: id !== null,
    refetchInterval: (query) => {
      const data = query.state.data;
      if (isTerminal(data?.status)) {
        return false;
      }
      if (data && data.updated_at !== lastUpdatedRef.current) {
        // The reply pipeline moved the conversation forward; reset the budget.
        lastUpdatedRef.current = data.updated_at;
        baselineRef.current = query.state.dataUpdateCount;
      }
      const attempts = query.state.dataUpdateCount - baselineRef.current;
      if (attempts >= MAX_POLL_ATTEMPTS) {
        return false;
      }
      return POLL_INTERVAL_MS;
    },
  });
}
