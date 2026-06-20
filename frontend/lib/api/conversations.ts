import { apiFetch } from "@/lib/api/client";
import type { Conversation, CreateConversationInput } from "@/lib/api/types";

/** Submits a new query and returns the pending conversation to poll on. */
export async function createConversation(
  input: CreateConversationInput,
): Promise<Conversation> {
  const body: CreateConversationInput = { message: input.message };
  if (input.scenario) {
    body.scenario = input.scenario;
  }
  return apiFetch<Conversation>("/api/conversations/", {
    method: "POST",
    body,
  });
}

/** Adds a follow-up user turn to an existing conversation. */
export async function addMessage(
  conversationId: string,
  content: string,
): Promise<Conversation> {
  return apiFetch<Conversation>(
    `/api/conversations/${conversationId}/messages/`,
    { method: "POST", body: { content } },
  );
}

/** Fetches a conversation by id; polled until it reaches a terminal status. */
export async function getConversation(
  conversationId: string,
): Promise<Conversation> {
  return apiFetch<Conversation>(`/api/conversations/${conversationId}/`);
}
