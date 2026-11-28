"use client";

import { Check, Copy, Sparkles } from "lucide-react";
import { AiAnalysis } from "@/components/assistant/ai-analysis";
import { TypingIndicator } from "@/components/assistant/typing-indicator";
import { Button } from "@/components/ui/button";
import { useCopy } from "@/hooks/use-copy";
import { formatFullDate, formatTime } from "@/lib/format";
import type { UiMessage } from "@/types";

interface Props {
  message: UiMessage;
  showConfidence?: boolean;
  defaultExpanded?: boolean;
}

export function AssistantMessage({ message, showConfidence = false, defaultExpanded = false }: Props) {
  const { copied, copy } = useCopy();
  const streaming = message.status === "streaming";
  const waiting = streaming && message.content === "";

  return (
    <article className="flex gap-3" aria-label="Assistant message" aria-busy={streaming}>
      <span className="mt-1 flex size-8 shrink-0 items-center justify-center gold-gradient rounded-full text-charcoal shadow-xs" aria-hidden>
        <Sparkles className="size-4" />
      </span>
      <div className="min-w-0 max-w-3xl flex-1">
        <div className="rounded-2xl rounded-tl-sm border bg-card px-4 py-3 shadow-xs">
          {waiting ? (
            <TypingIndicator />
          ) : (
            // Plain text with preserved line breaks: model output is never injected as HTML.
            <p className="text-[15px] leading-relaxed break-words whitespace-pre-wrap">{message.content}</p>
          )}
          {message.analysis && <AiAnalysis analysis={message.analysis} showConfidence={showConfidence} defaultExpanded={defaultExpanded} />}
        </div>
        {!streaming && (
          <div className="mt-1 flex items-center gap-2 pl-1 text-xs text-muted-foreground">
            <time dateTime={message.createdAt} title={formatFullDate(message.createdAt)}>{formatTime(message.createdAt)}</time>
            <Button variant="ghost" size="sm" className="h-6 px-2 text-xs" onClick={() => void copy(message.content)} aria-label="Copy response">
              {copied ? <Check /> : <Copy />}
              {copied ? "Copied" : "Copy"}
            </Button>
          </div>
        )}
      </div>
    </article>
  );
}
