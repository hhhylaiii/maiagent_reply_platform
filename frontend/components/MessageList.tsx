import type { Message } from "@/lib/api/types";
import { MessageBubble } from "./MessageBubble";

interface MessageListProps {
  messages: Message[];
  /** Shows a "thinking" placeholder while a reply is being generated. */
  thinking?: boolean;
}

/** Scrollable list of conversation turns with an optional thinking indicator. */
export function MessageList({ messages, thinking = false }: MessageListProps) {
  if (messages.length === 0 && !thinking) {
    return (
      <p className="py-8 text-center text-sm text-neutral-500">
        Send a message to start the conversation.
      </p>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      {messages.map((message) => (
        <MessageBubble
          key={message.id}
          role={message.role}
          content={message.content}
        />
      ))}
      {thinking && (
        <div
          data-testid="thinking-indicator"
          className="flex justify-start"
          aria-live="polite"
        >
          <div className="rounded-2xl bg-neutral-900 px-4 py-2 text-sm text-neutral-500 ring-1 ring-neutral-800">
            Thinking…
          </div>
        </div>
      )}
    </div>
  );
}
