"use client";

import { AlertCircle, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { formatFullDate, formatTime } from "@/lib/format";
import type { UiMessage } from "@/types";

interface Props {
  message: UiMessage;
  onRetry?: (messageId: string) => void;
  retryDisabled?: boolean;
}

export function UserMessage({ message, onRetry, retryDisabled }: Props) {
  const failed = message.status === "failed";
  return (
    <article className="flex flex-col items-end gap-1" aria-label="Your message">
      <div className="max-w-[85%] rounded-2xl rounded-tr-sm bg-charcoal px-4 py-2.5 text-[15px] leading-relaxed break-words whitespace-pre-wrap text-[#fafaf9] shadow-xs dark:bg-[#3f3f46] sm:max-w-[75%]">
        {message.content}
      </div>
      <div className="flex items-center gap-2 pr-1 text-xs text-muted-foreground">
        <time dateTime={message.createdAt} title={formatFullDate(message.createdAt)}>{formatTime(message.createdAt)}</time>
        {message.status === "sending" && <span>Sending…</span>}
      </div>
      {failed && (
        <div role="alert" className="flex max-w-[85%] items-start gap-2 rounded-xl border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive sm:max-w-[75%]">
          <AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden />
          <div className="min-w-0 flex-1">
            <p>{message.error ?? "Something went wrong."}</p>
            {onRetry && (
              <Button variant="outline" size="sm" className="mt-2 border-destructive/40 text-destructive hover:bg-destructive/10" disabled={retryDisabled} onClick={() => onRetry(message.id)}>
                <RotateCcw />Retry
              </Button>
            )}
          </div>
        </div>
      )}
    </article>
  );
}
