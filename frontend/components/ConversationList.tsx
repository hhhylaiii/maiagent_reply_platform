"use client";

import type { ConversationStatus, ConversationSummary } from "@/lib/api/types";
import {
  flattenConversationPages,
  useConversationList,
} from "@/lib/hooks/useConversationList";

interface ConversationListProps {
  /** Currently open conversation, or null for an unsaved new chat. */
  selectedId: string | null;
  onSelect: (id: string) => void;
}

/** Short, human-readable label for each conversation status. */
const STATUS_LABELS: Record<ConversationStatus, string> = {
  pending: "Pending",
  processing: "Thinking",
  completed: "Done",
  failed: "Failed",
};

const STATUS_STYLES: Record<ConversationStatus, string> = {
  pending: "text-amber-400",
  processing: "text-amber-400",
  completed: "text-emerald-400",
  failed: "text-red-400",
};

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return date.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** Title falls back to the latest preview, then a placeholder, so an item is
 * never blank while a reply is still pending. */
function itemTitle(item: ConversationSummary): string {
  return item.title || item.last_message_preview || "New conversation";
}

/**
 * Sidebar listing the user's past conversations (issue #36). Clicking an item
 * reopens it; "Load more" pages through the DRF list. Starting a New chat no
 * longer discards history — every prior conversation stays here.
 */
export function ConversationList({ selectedId, onSelect }: ConversationListProps) {
  const {
    data,
    isLoading,
    isError,
    hasNextPage,
    fetchNextPage,
    isFetchingNextPage,
  } = useConversationList();

  const conversations = flattenConversationPages(data);

  return (
    <nav
      aria-label="Conversations"
      className="flex h-full flex-col gap-1 overflow-y-auto"
    >
      {isLoading && (
        <p className="px-3 py-2 text-sm text-neutral-500">Loading…</p>
      )}

      {isError && (
        <p className="px-3 py-2 text-sm text-amber-500">
          Could not load conversations.
        </p>
      )}

      {!isLoading && !isError && conversations.length === 0 && (
        <p className="px-3 py-2 text-sm text-neutral-500">
          No conversations yet.
        </p>
      )}

      {conversations.map((item) => {
        const selected = item.id === selectedId;
        return (
          <button
            key={item.id}
            type="button"
            onClick={() => onSelect(item.id)}
            aria-current={selected ? "true" : undefined}
            className={`flex flex-col gap-1 rounded-lg border px-3 py-2 text-left transition ${
              selected
                ? "border-neutral-700 bg-neutral-900"
                : "border-transparent hover:bg-neutral-900/60"
            }`}
          >
            <span className="truncate text-sm text-neutral-200">
              {itemTitle(item)}
            </span>
            {item.last_message_preview && (
              <span className="truncate text-xs text-neutral-500">
                {item.last_message_preview}
              </span>
            )}
            <span className="flex items-center gap-2 text-[11px] text-neutral-600">
              {item.scenario && <span>{item.scenario}</span>}
              <span className={STATUS_STYLES[item.status]}>
                {STATUS_LABELS[item.status]}
              </span>
              <span>{formatTimestamp(item.updated_at)}</span>
            </span>
          </button>
        );
      })}

      {hasNextPage && (
        <button
          type="button"
          onClick={() => fetchNextPage()}
          disabled={isFetchingNextPage}
          className="mt-1 rounded-lg border border-neutral-800 px-3 py-2 text-sm text-neutral-400 transition hover:bg-neutral-900 disabled:opacity-50"
        >
          {isFetchingNextPage ? "Loading…" : "Load more"}
        </button>
      )}
    </nav>
  );
}
