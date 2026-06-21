import { apiFetch } from "@/lib/api/client";
import type {
  Conversation,
  ConversationSummary,
  CreateConversationInput,
  Paginated,
} from "@/lib/api/types";

/**
 * Lists the authenticated user's conversations for the sidebar, newest first.
 * Returns the DRF pagination envelope; pass a 1-based `page` to load more. The
 * first page omits the `page` query param to match DRF's canonical first-page
 * URL.
 */
export async function listConversations(
  page = 1,
): Promise<Paginated<ConversationSummary>> {
  const query = page > 1 ? `?page=${page}` : "";
  return apiFetch<Paginated<ConversationSummary>>(
    `/api/conversations/${query}`,
  );
}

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

/**
 * Hard-deletes a conversation. The server cascades to its messages and returns
 * 204 No Content, so there is nothing to read back (issue #38).
 */
export async function deleteConversation(
  conversationId: string,
): Promise<void> {
  await apiFetch<void>(`/api/conversations/${conversationId}/`, {
    method: "DELETE",
  });
}
