import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/services/api-client";
import type { ChatResponse } from "@/types";

const streamChat = vi.fn();
vi.mock("@/services/assistant", () => ({ streamChat: (...a: unknown[]) => streamChat(...a) }));
vi.mock("@/services/conversations", () => ({ listMessages: vi.fn(), listConversations: vi.fn().mockResolvedValue({ items: [] }) }));

import { useChatStore } from "@/stores/chat-store";

const response: ChatResponse = {
  conversation_id: "c1", message_id: "a1", user_message_id: "u1", response: "Sure!", primary_intent: "GENERAL",
  intents: ["GENERAL"], target_agents: ["general_assistant"], intent_reason: "A general question.", confidence: 0.9,
  requires_action: false, requires_clarification: false, clarification_question: null, extracted_entities: [],
  execution_status: "completed", created_at: "2026-01-01T00:00:00Z",
};

describe("chat store", () => {
  beforeEach(() => {
    streamChat.mockReset();
    useChatStore.getState().reset();
  });

  it("shows the user message immediately, then replaces placeholders with server ids and analysis", async () => {
    let release!: () => void;
    streamChat.mockImplementation(async (_body, handlers) => {
      handlers.onToken("Su");
      await new Promise<void>((r) => (release = r));
      return response;
    });
    const pending = useChatStore.getState().send("  Hi  ");
    await Promise.resolve();
    let s = useChatStore.getState();
    expect(s.sending).toBe(true);
    expect(s.messages[0]).toMatchObject({ role: "user", content: "Hi", status: "sending" });
    expect(s.messages[1]).toMatchObject({ role: "assistant", content: "Su", status: "streaming" });
    release();
    await pending;
    s = useChatStore.getState();
    expect(s.sending).toBe(false);
    expect(s.conversationId).toBe("c1");
    expect(s.messages.map((m) => m.id)).toEqual(["u1", "a1"]);
    expect(s.messages[1].executionStatus).toBe(response.execution_status);
  });

  it("rejects empty input and ignores sends while one is in flight", async () => {
    expect(await useChatStore.getState().send("   ")).toMatch(/empty/i);
    expect(streamChat).not.toHaveBeenCalled();
    let release!: () => void;
    streamChat.mockImplementation(() => new Promise<ChatResponse>((r) => (release = () => r(response))));
    const first = useChatStore.getState().send("one");
    await useChatStore.getState().send("two");
    expect(streamChat).toHaveBeenCalledTimes(1);
    release();
    await first;
  });

  it("marks the user message failed and retries with the SAME client_request_id", async () => {
    streamChat.mockRejectedValueOnce(new ApiError(502, "llm_provider_error", "The AI provider failed. Please retry."));
    await useChatStore.getState().send("hello");
    let s = useChatStore.getState();
    expect(s.messages).toHaveLength(1);
    expect(s.messages[0]).toMatchObject({ status: "failed", error: "The AI provider failed. Please retry.", errorCode: "llm_provider_error" });
    const firstId = streamChat.mock.calls[0][0].client_request_id;

    streamChat.mockResolvedValueOnce(response);
    await useChatStore.getState().retry(s.messages[0].id);
    expect(streamChat.mock.calls[1][0].client_request_id).toBe(firstId);
    s = useChatStore.getState();
    expect(s.messages.map((m) => m.role)).toEqual(["user", "assistant"]);
    expect(s.messages[0].status).toBe("done");
  });
});
