import { ApiError, apiJson, request } from "@/services/api-client";
import { parseSse } from "@/services/sse";
import type { ChatRequest, ChatResponse, HealthResponse, IntentAnalysis } from "@/types";

export function sendChat(body: ChatRequest, signal?: AbortSignal): Promise<ChatResponse> {
  return apiJson<ChatResponse>("/assistant/chat", { method: "POST", body, signal });
}

export function getHealth(): Promise<HealthResponse> {
  return apiJson<HealthResponse>("/assistant/health");
}

export interface StreamHandlers {
  onConversation?: (data: { conversation_id: string; user_message_id: string }) => void;
  onIntent?: (analysis: IntentAnalysis) => void;
  onToken?: (text: string) => void;
}

/**
 * Streams a chat turn over SSE (fetch + ReadableStream; EventSource cannot POST).
 * Falls back to the non-streaming endpoint when the response has no readable body.
 * Resolves with the final ChatResponse; throws ApiError on failure.
 */
export async function streamChat(body: ChatRequest, handlers: StreamHandlers = {}, signal?: AbortSignal): Promise<ChatResponse> {
  const res = await request("/assistant/chat/stream", { method: "POST", body, signal, headers: { Accept: "text/event-stream" } });
  if (!res.body) {
    const result = await sendChat(body, signal);
    handlers.onConversation?.({ conversation_id: result.conversation_id, user_message_id: result.user_message_id });
    handlers.onIntent?.(result);
    handlers.onToken?.(result.response);
    return result;
  }

  let final: ChatResponse | null = null;
  for await (const frame of parseSse(res.body)) {
    let data: unknown;
    try {
      data = JSON.parse(frame.data);
    } catch {
      continue;
    }
    switch (frame.event) {
      case "conversation":
        handlers.onConversation?.(data as { conversation_id: string; user_message_id: string });
        break;
      case "intent":
        handlers.onIntent?.(data as IntentAnalysis);
        break;
      case "token":
        handlers.onToken?.((data as { text: string }).text);
        break;
      case "done":
        final = data as ChatResponse;
        break;
      case "error": {
        const err = data as { code?: string; message?: string };
        throw new ApiError(502, err.code ?? "stream_error", err.message ?? "The assistant failed to respond.");
      }
    }
  }
  if (!final) throw new ApiError(502, "stream_interrupted", "The response was interrupted. Please retry.");
  return final;
}
