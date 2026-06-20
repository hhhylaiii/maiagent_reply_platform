"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { addMessage, createConversation } from "@/lib/api/conversations";
import type { Conversation } from "@/lib/api/types";
import { isTerminal, useConversation } from "@/lib/hooks/useConversation";
import { MessageInput } from "./MessageInput";
import { MessageList } from "./MessageList";
import { ScenarioSelect } from "./ScenarioSelect";

interface ChatPanelProps {
  /** Called when the user signs out. */
  onLogout: () => void;
}

/**
 * Drives the chat: creates a conversation on the first message, adds follow-up
 * turns, and polls the active conversation until each reply lands.
 */
export function ChatPanel({ onLogout }: ChatPanelProps) {
  const queryClient = useQueryClient();
  const [scenario, setScenario] = useState("");
  const [conversationId, setConversationId] = useState<string | null>(null);

  const conversationQuery = useConversation(conversationId);
  const conversation = conversationQuery.data;

  // Seed the cache so polling picks up the freshly returned (pending) state
  // without waiting for the first interval tick.
  function adoptConversation(next: Conversation) {
    setConversationId(next.id);
    queryClient.setQueryData(["conversation", next.id], next);
  }

  const sendMutation = useMutation({
    mutationFn: (content: string) =>
      conversationId === null
        ? createConversation({ message: content, scenario })
        : addMessage(conversationId, content),
    onSuccess: adoptConversation,
  });

  function handleNewConversation() {
    setConversationId(null);
    sendMutation.reset();
  }

  const status = conversation?.status;
  const settled = isTerminal(status);
  // Polling stops (fetchStatus idle) while still non-terminal only when the
  // poll cap was reached — surface that instead of an endless spinner.
  const timedOut =
    conversation !== undefined &&
    !settled &&
    conversationQuery.fetchStatus === "idle";
  const thinking = conversation !== undefined && !settled && !timedOut;
  const busy = sendMutation.isPending || thinking;

  return (
    <div className="mx-auto flex h-screen max-w-2xl flex-col gap-4 p-4">
      <header className="flex items-center justify-between gap-4">
        <ScenarioSelect
          value={scenario}
          onChange={setScenario}
          // Scenario is fixed once a conversation exists; start a new one to change it.
          disabled={conversationId !== null}
        />
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleNewConversation}
            disabled={conversationId === null}
            className="rounded-lg border border-neutral-800 px-3 py-1 text-sm text-neutral-300 transition hover:bg-neutral-900 disabled:cursor-not-allowed disabled:opacity-40"
          >
            New chat
          </button>
          <button
            type="button"
            onClick={onLogout}
            className="rounded-lg px-3 py-1 text-sm text-neutral-500 transition hover:text-neutral-200"
          >
            Sign out
          </button>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto rounded-2xl border border-neutral-900 bg-neutral-950 p-4">
        <MessageList
          messages={conversation?.messages ?? []}
          thinking={thinking}
        />

        {status === "failed" && (
          <p
            role="alert"
            className="mt-3 rounded-xl bg-red-950/40 px-4 py-2 text-sm text-red-300 ring-1 ring-red-900"
          >
            Sorry, something went wrong generating a reply. Please try again.
          </p>
        )}

        {timedOut && (
          <p
            role="alert"
            className="mt-3 rounded-xl bg-amber-950/40 px-4 py-2 text-sm text-amber-300 ring-1 ring-amber-900"
          >
            This is taking longer than expected. Please try again in a moment.
          </p>
        )}

        {sendMutation.isError && (
          <p
            role="alert"
            className="mt-3 rounded-xl bg-red-950/40 px-4 py-2 text-sm text-red-300 ring-1 ring-red-900"
          >
            Could not send your message. Please try again.
          </p>
        )}
      </div>

      <MessageInput onSend={(content) => sendMutation.mutate(content)} disabled={busy} />
    </div>
  );
}
