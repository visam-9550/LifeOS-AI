import { create } from "zustand";
import { makeRequestId } from "@/lib/utils";
import { validateMessage } from "@/schemas/chat";
import { streamChat } from "@/services/assistant";
import { ApiError } from "@/services/api-client";
import { listMessages } from "@/services/conversations";
import { useConversationStore } from "@/stores/conversation-store";
import type { ApiMessage, ChatResponse, IntentAnalysis, UiMessage } from "@/types";

interface ChatState {
  conversationId: string | null;
  messages: UiMessage[];
  sending: boolean;
  loadingHistory: boolean;
  historyError: string | null;
  hasMore: boolean;
  nextCursor: string | null;
  /** Returns an error string when the input is rejected (e.g. empty), otherwise null. */
  send: (raw: string) => Promise<string | null>;
  retry: (messageId: string) => Promise<void>;
  open: (conversationId: string) => Promise<void>;
  loadOlder: () => Promise<void>;
  reset: () => void;
}

let epoch = 0; // bumped on reset/open so stale async results are discarded

export function fromApiMessage(m: ApiMessage): UiMessage {
  const meta = m.metadata ?? {};
  const analysis: IntentAnalysis | undefined =
    m.role === "assistant" && m.intent
      ? {
          primary_intent: m.intent,
          intents: meta.intents?.length ? meta.intents : [m.intent],
          target_agents: m.target_agents,
          intent_reason: m.intent_reason ?? "",
          confidence: meta.confidence,
          requires_action: meta.requires_action,
          requires_clarification: meta.requires_clarification,
          clarification_question: meta.clarification_question,
          extracted_entities: meta.extracted_entities,
          execution_status: meta.execution_status,
        }
      : undefined;
  return {
    id: m.id,
    role: m.role,
    content: m.content,
    createdAt: m.created_at,
    status: m.role === "user" && m.status === "failed" ? "failed" : "done",
    error: m.role === "user" && m.status === "failed" ? "This message did not get a response." : undefined,
    analysis,
  };
}

function analysisFromResponse(r: ChatResponse): IntentAnalysis {
  return {
    primary_intent: r.primary_intent,
    intents: r.intents,
    target_agents: r.target_agents,
    intent_reason: r.intent_reason,
    confidence: r.confidence,
    requires_action: r.requires_action,
    requires_clarification: r.requires_clarification,
    clarification_question: r.clarification_question,
    extracted_entities: r.extracted_entities,
    execution_status: r.execution_status,
  };
}

export const useChatStore = create<ChatState>((set, get) => {
  const patch = (id: string, change: Partial<UiMessage>) =>
    set((s) => ({ messages: s.messages.map((m) => (m.id === id ? { ...m, ...change } : m)) }));

  /** Runs one assistant turn for an already-displayed user message. */
  async function run(userLocalId: string, content: string, clientRequestId: string) {
    const myEpoch = epoch;
    const assistantLocalId = `assistant-${clientRequestId}`;
    const wasNewConversation = get().conversationId === null;
    set((s) => {
      const placeholder: UiMessage = { id: assistantLocalId, role: "assistant", content: "", createdAt: new Date().toISOString(), status: "streaming" };
      const next: UiMessage[] = [...s.messages.filter((m) => m.id !== assistantLocalId), placeholder].map((m) =>
        m.id === userLocalId ? { ...m, status: "sending", error: undefined, errorCode: undefined } : m,
      );
      return { sending: true, messages: next };
    });
    const alive = () => myEpoch === epoch;
    try {
      const result = await streamChat(
        { conversation_id: get().conversationId, content, client_request_id: clientRequestId },
        {
          onConversation: (d) => alive() && set({ conversationId: d.conversation_id }),
          onIntent: (analysis) => alive() && patch(assistantLocalId, { analysis }),
          onToken: (text) =>
            alive() &&
            set((s) => ({ messages: s.messages.map((m) => (m.id === assistantLocalId ? { ...m, content: m.content + text } : m)) })),
        },
      );
      if (!alive()) return;
      set((s) => ({
        conversationId: result.conversation_id,
        messages: s.messages.map((m) => {
          if (m.id === assistantLocalId)
            return { ...m, id: result.message_id, content: result.response, createdAt: result.created_at, status: "done", analysis: analysisFromResponse(result) };
          if (m.id === userLocalId) return { ...m, id: result.user_message_id, status: "done" };
          return m;
        }),
      }));
      const conversations = useConversationStore.getState();
      void conversations.refresh();
      if (wasNewConversation) conversations.refreshSoon();
    } catch (e) {
      if (!alive()) return;
      const err = e instanceof ApiError ? e : null;
      set((s) => ({
        messages: s.messages
          .filter((m) => m.id !== assistantLocalId)
          .map((m) =>
            m.id === userLocalId
              ? { ...m, status: "failed", error: err?.message ?? "Could not reach the assistant. Check your connection.", errorCode: err?.code }
              : m,
          ),
      }));
    } finally {
      if (alive()) set({ sending: false });
    }
  }

  return {
    conversationId: null,
    messages: [],
    sending: false,
    loadingHistory: false,
    historyError: null,
    hasMore: false,
    nextCursor: null,

    async send(raw) {
      if (get().sending) return null; // prevent duplicate submissions while a request is in flight
      const check = validateMessage(raw);
      if (!check.ok) return check.error;
      const clientRequestId = makeRequestId();
      const localId = `user-${clientRequestId}`;
      set((s) => ({
        messages: [
          ...s.messages,
          { id: localId, role: "user", content: check.value, createdAt: new Date().toISOString(), status: "sending", clientRequestId },
        ],
      }));
      await run(localId, check.value, clientRequestId);
      return null;
    },

    async retry(messageId) {
      if (get().sending) return;
      const target = get().messages.find((m) => m.id === messageId);
      if (!target || target.role !== "user" || target.status !== "failed") return;
      // Reuse the original client_request_id so the server does not store a duplicate user message.
      await run(target.id, target.content, target.clientRequestId ?? makeRequestId());
    },

    async open(conversationId) {
      const myEpoch = ++epoch;
      set({ conversationId, messages: [], sending: false, loadingHistory: true, historyError: null, hasMore: false, nextCursor: null });
      try {
        const page = await listMessages(conversationId);
        if (myEpoch !== epoch) return;
        set({ messages: page.items.map(fromApiMessage), hasMore: page.has_more, nextCursor: page.next_cursor, loadingHistory: false });
      } catch (e) {
        if (myEpoch !== epoch) return;
        set({ loadingHistory: false, historyError: e instanceof Error ? e.message : "Could not load this conversation." });
      }
    },

    async loadOlder() {
      const { conversationId, nextCursor, hasMore } = get();
      if (!conversationId || !hasMore || !nextCursor) return;
      const myEpoch = epoch;
      const page = await listMessages(conversationId, { before: nextCursor });
      if (myEpoch !== epoch) return;
      set((s) => ({ messages: [...page.items.map(fromApiMessage), ...s.messages], hasMore: page.has_more, nextCursor: page.next_cursor }));
    },

    reset() {
      epoch++;
      set({ conversationId: null, messages: [], sending: false, loadingHistory: false, historyError: null, hasMore: false, nextCursor: null });
    },
  };
});
