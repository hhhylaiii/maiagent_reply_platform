import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { UseQueryResult } from "@tanstack/react-query";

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
/** A conversation query plus whether its polling gave up at the cap. */
export type ConversationPoll = UseQueryResult<Conversation> & {
  /**
   * True only when polling stopped because the poll cap was reached while the
   * conversation was still non-terminal — i.e. the reply genuinely never landed
   * in time. This is distinct from the idle gaps *between* normal polls (where
   * `fetchStatus` is also `"idle"`), so consumers can tell a real give-up from a
   * reply that is still healthily in flight.
   */
  timedOut: boolean;
};

export function useConversation(id: string | null): ConversationPoll {
  const baselineRef = useRef(0);
  const lastUpdatedRef = useRef<string | null>(null);
  const [timedOut, setTimedOut] = useState(false);

  // A new conversation gets a fresh verdict; clears a stale give-up flag.
  useEffect(() => {
    setTimedOut(false);
  }, [id]);

  const query = useQuery<Conversation>({
    queryKey: ["conversation", id],
    queryFn: () => getConversation(id as string),
    enabled: id !== null,
    refetchInterval: (query) => {
      const data = query.state.data;
      if (isTerminal(data?.status)) {
        setTimedOut(false);
        return false;
      }
      if (data && data.updated_at !== lastUpdatedRef.current) {
        // The reply pipeline moved the conversation forward; reset the budget.
        lastUpdatedRef.current = data.updated_at;
        baselineRef.current = query.state.dataUpdateCount;
        setTimedOut(false);
      }
      const attempts = query.state.dataUpdateCount - baselineRef.current;
      if (attempts >= MAX_POLL_ATTEMPTS) {
        // Give up, and flag it so the UI can say so instead of spinning. Setting
        // the same value is a no-op, so this stays stable across interval ticks.
        setTimedOut(true);
        return false;
      }
      return POLL_INTERVAL_MS;
    },
  });

  return { ...query, timedOut };
}
