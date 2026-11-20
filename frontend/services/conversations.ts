import { apiJson } from "@/services/api-client";
import type { Conversation, ConversationPage, ConversationStatus, MessagePage } from "@/types";

export interface ListParams {
  page?: number;
  page_size?: number;
  status?: ConversationStatus;
  q?: string;
}

export function listConversations(params: ListParams = {}, signal?: AbortSignal): Promise<ConversationPage> {
  return apiJson<ConversationPage>("/conversations", { query: { page: 1, page_size: 30, status: "active", ...params }, signal });
}

export function createConversation(title?: string): Promise<Conversation> {
  return apiJson<Conversation>("/conversations", { method: "POST", body: title ? { title } : {} });
}

export function updateConversation(id: string, patch: { title?: string; status?: ConversationStatus }): Promise<Conversation> {
  return apiJson<Conversation>(`/conversations/${encodeURIComponent(id)}`, { method: "PATCH", body: patch });
}

export function deleteConversation(id: string): Promise<void> {
  return apiJson<void>(`/conversations/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function listMessages(id: string, opts: { limit?: number; before?: string } = {}, signal?: AbortSignal): Promise<MessagePage> {
  return apiJson<MessagePage>(`/conversations/${encodeURIComponent(id)}/messages`, {
    query: { limit: opts.limit ?? 50, before: opts.before },
    signal,
  });
}
