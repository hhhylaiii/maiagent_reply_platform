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
            ? "bg-indigo-600 text-white"
            : "bg-white text-slate-800 shadow-sm ring-1 ring-slate-200"
        }`}
      >
        {content}
      </div>
    </div>
  );
}
