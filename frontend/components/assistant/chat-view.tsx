"use client";

import { useEffect } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { AlertCircle, Loader2 } from "lucide-react";
import { Composer } from "@/components/assistant/composer";
import { MessageList } from "@/components/assistant/message-list";
import { WelcomeScreen } from "@/components/assistant/welcome-screen";
import { Button } from "@/components/ui/button";
import { useAuthStore } from "@/stores/auth-store";
import { useChatStore } from "@/stores/chat-store";

/** Chat container: URL (`?c=<id>`) <-> chat store sync, welcome state, messages, composer. */
export function ChatView() {
  const router = useRouter();
  const pathname = usePathname();
  const param = useSearchParams().get("c");
  const user = useAuthStore((s) => s.user);
  const { conversationId, messages, sending, loadingHistory, historyError, hasMore, send, retry, open, loadOlder } = useChatStore();

  // URL changed (sidebar click, back/forward): load that conversation, or clear on bare /assistant.
  useEffect(() => {
    const store = useChatStore.getState();
    if (param && param !== store.conversationId) void open(param);
    else if (!param && store.conversationId && !store.sending) store.reset();
  }, [param, open]);

  // A first message created a conversation: reflect its id in the URL.
  useEffect(() => {
    if (conversationId && conversationId !== param) router.replace(`${pathname}?c=${conversationId}`);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conversationId]);

  const empty = messages.length === 0 && !loadingHistory && !historyError;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto">
        {loadingHistory && (
          <div className="flex justify-center py-16 text-muted-foreground" role="status" aria-label="Loading conversation">
            <Loader2 className="size-5 animate-spin" />
          </div>
        )}
        {historyError && (
          <div role="alert" className="mx-auto mt-16 flex max-w-sm flex-col items-center gap-3 text-center">
            <AlertCircle className="size-6 text-destructive" aria-hidden />
            <p className="text-sm">{historyError}</p>
            <Button variant="outline" size="sm" onClick={() => (param ? void open(param) : useChatStore.getState().reset())}>Try again</Button>
          </div>
        )}
        {empty && <WelcomeScreen name={user?.full_name} disabled={sending} onPick={(t) => void send(t)} />}
        {messages.length > 0 && (
          <MessageList
            messages={messages}
            sending={sending}
            hasMore={hasMore}
            onLoadOlder={() => void loadOlder()}
            onRetry={(id) => void retry(id)}
            showConfidence={user?.preferences.show_confidence}
            defaultExpanded={user?.preferences.expand_analysis}
          />
        )}
      </div>
      <Composer onSend={send} loading={sending} disabled={loadingHistory} autoFocusKey={conversationId} />
    </div>
  );
}
