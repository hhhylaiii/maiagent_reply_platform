/** API response and request shapes mirroring the Django REST contract. */

export type ConversationStatus =
  | "pending"
  | "processing"
  | "completed"
  | "failed";

export type MessageRole = "user" | "assistant";

export interface Message {
  id: number;
  role: MessageRole;
  content: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface Conversation {
  id: string;
  scenario: string | null;
  status: ConversationStatus;
  messages: Message[];
  created_at: string;
  updated_at: string;
}

export interface Scenario {
  slug: string;
  name: string;
  description: string;
  config: Record<string, unknown>;
  is_default: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface AuthTokenResponse {
  token: string;
}

export interface CreateConversationInput {
  message: string;
  scenario?: string | null;
}
