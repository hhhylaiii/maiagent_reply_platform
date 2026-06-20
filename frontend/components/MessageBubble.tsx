import type { MessageRole } from "@/lib/api/types";

interface MessageBubbleProps {
  role: MessageRole;
  content: string;
}

/** A single chat turn, aligned and coloured by role. */
export function MessageBubble({ role, content }: MessageBubbleProps) {
  const isUser = role === "user";
  return (
    <div
      data-testid="message-bubble"
      data-role={role}
      className={`flex ${isUser ? "justify-end" : "justify-start"}`}
    >
      <div
        className={`max-w-[80%] whitespace-pre-wrap rounded-2xl px-4 py-2 text-sm ${
          isUser
            ? "bg-white text-neutral-900"
            : "bg-neutral-900 text-neutral-100 ring-1 ring-neutral-800"
        }`}
      >
        {content}
      </div>
    </div>
  );
}
