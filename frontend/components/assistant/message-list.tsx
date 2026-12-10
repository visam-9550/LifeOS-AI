"use client";

import { useEffect, useRef } from "react";
import { AssistantMessage } from "@/components/assistant/assistant-message";
import { UserMessage } from "@/components/assistant/user-message";
import { Button } from "@/components/ui/button";
import type { Execution, UiMessage } from "@/types";

interface Props {
  messages: UiMessage[];
  sending?: boolean;
  onSend?: (text: string) => void;
  onExecutionChange?: (messageId: string, execution: Execution) => void;
  hasMore?: boolean;
  onLoadOlder?: () => void;
  onRetry: (messageId: string) => void;
}

export function MessageList({ messages, sending, hasMore, onLoadOlder, onRetry, onSend, onExecutionChange }: Props) {
  const endRef = useRef<HTMLDivElement>(null);
  const last = messages[messages.length - 1];
  const latestAssistant = last?.role === "assistant" ? last.id : null; // only the newest reply's questions and suggestions are clickable

  // Keep the newest content in view while messages arrive / stream in.
  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [messages.length, last?.content.length, last?.status]);

  return (
    <div className="mx-auto w-full max-w-3xl space-y-6 px-4 py-6" role="log" aria-live="polite" aria-label="Conversation">
      {hasMore && (
        <div className="flex justify-center">
          <Button variant="outline" size="sm" onClick={onLoadOlder}>Load earlier messages</Button>
        </div>
      )}
      {messages.map((m) =>
        m.role === "user" ? (
          <UserMessage key={m.id} message={m} onRetry={onRetry} retryDisabled={sending} />
        ) : (
          <AssistantMessage key={m.id} message={m} latest={m.id === latestAssistant} sending={sending}
                            onSend={onSend} onExecutionChange={onExecutionChange} />
        ),
      )}
      <div ref={endRef} />
    </div>
  );
}
