"use client";

import type { ConversationStatus, ConversationSummary } from "@/lib/api/types";
import {
  flattenConversationPages,
  useConversationList,
  useDeleteConversation,
} from "@/lib/hooks/useConversationList";

interface ConversationListProps {
  /** Currently open conversation, or null for an unsaved new chat. */
  selectedId: string | null;
  onSelect: (id: string) => void;
  /** Notified after a conversation is deleted, so the parent can react (e.g.
   * close it if it was the open one). */
  onDeleted?: (id: string) => void;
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
export function ConversationList({
  selectedId,
  onSelect,
  onDeleted,
}: ConversationListProps) {
  const {
    data,
    isLoading,
    isError,
    hasNextPage,
    fetchNextPage,
    isFetchingNextPage,
  } = useConversationList();

  const deleteMutation = useDeleteConversation();
  const conversations = flattenConversationPages(data);

  // Guard the destructive action behind a confirm, then let the parent react
  // (the open conversation may have just been removed). A hard delete cannot be
  // undone, so the prompt is intentional friction.
  function handleDelete(id: string, title: string) {
    if (!window.confirm(`Delete "${title}"? This cannot be undone.`)) {
      return;
    }
    deleteMutation.mutate(id, {
      onSuccess: () => onDeleted?.(id),
    });
  }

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

      {deleteMutation.isError && (
        <p role="alert" className="px-3 py-2 text-sm text-amber-500">
          Could not delete the conversation. Please try again.
        </p>
      )}

      {!isLoading && !isError && conversations.length === 0 && (
        <p className="px-3 py-2 text-sm text-neutral-500">
          No conversations yet.
        </p>
      )}

      {conversations.map((item) => {
        const selected = item.id === selectedId;
        const title = itemTitle(item);
        return (
          <div
            key={item.id}
            className={`group flex items-center rounded-lg border transition ${
              selected
                ? "border-neutral-700 bg-neutral-900"
                : "border-transparent hover:bg-neutral-900/60"
            }`}
          >
            <button
              type="button"
              onClick={() => onSelect(item.id)}
              aria-current={selected ? "true" : undefined}
              // Explicit label so the accessible name is just the title, not the
              // concatenation of every child span (preview, status, timestamp).
              aria-label={title}
              className="flex min-w-0 flex-1 flex-col gap-1 px-3 py-2 text-left"
            >
              <span className="truncate text-sm text-neutral-200">{title}</span>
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
            <button
              type="button"
              onClick={() => handleDelete(item.id, title)}
              // Scope the disabled state to the row actually being deleted, so a
              // pending delete doesn't grey out every other row's control.
              disabled={
                deleteMutation.isPending && deleteMutation.variables === item.id
              }
              // Per-item label names which conversation this removes, for screen
              // readers (the visible glyph is decorative, hence aria-hidden).
              aria-label={`Delete conversation: ${title}`}
              title="Delete conversation"
              className="mr-1 shrink-0 rounded-md px-2 py-1 text-neutral-600 opacity-0 transition hover:bg-red-950/40 hover:text-red-300 focus-visible:opacity-100 group-hover:opacity-100 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <svg
                aria-hidden="true"
                viewBox="0 0 14 14"
                className="h-3.5 w-3.5"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.6"
                strokeLinecap="round"
              >
                <path d="M3 3l8 8M11 3l-8 8" />
              </svg>
            </button>
          </div>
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
