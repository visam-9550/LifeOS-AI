"use client";

import { Check, CircleAlert, CircleHelp, Copy, ShieldCheck, Sparkles, X } from "lucide-react";
import { ExecutionCard } from "@/components/assistant/execution-card";
import { FollowUpCard } from "@/components/assistant/follow-up-card";
import { LinkifiedText } from "@/components/assistant/linkified-text";
import { TypingIndicator } from "@/components/assistant/typing-indicator";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useCopy } from "@/hooks/use-copy";
import { formatFullDate, formatTime } from "@/lib/format";
import type { Execution, ExecutionStatus, UiMessage } from "@/types";

interface Props {
  message: UiMessage;
  /** The newest reply: its questions and suggestions can be answered with one click. */
  latest?: boolean;
  sending?: boolean;
  onSend?: (text: string) => void;
  onExecutionChange?: (messageId: string, execution: Execution) => void;
}

const OUTCOME: Partial<Record<ExecutionStatus, { label: string; variant: "success" | "warning" | "danger" | "info" | "ai" | "pending"; icon: typeof Check }>> = {
  executed: { label: "Done", variant: "success", icon: Check },
  partially_executed: { label: "Partly done", variant: "warning", icon: CircleAlert },
  execution_failed: { label: "Couldn't complete", variant: "danger", icon: CircleAlert },
  clarification_needed: { label: "Needs details", variant: "info", icon: CircleHelp },
  awaiting_confirmation: { label: "Needs your confirmation", variant: "ai", icon: ShieldCheck },
  execution_cancelled: { label: "Cancelled", variant: "pending", icon: X },
};

const EXECUTION_TO_STATUS: Record<string, ExecutionStatus> = {
  AWAITING_CONFIRMATION: "awaiting_confirmation", COMPLETED: "executed", PARTIALLY_COMPLETED: "partially_executed", FAILED: "execution_failed",
  CANCELLED: "execution_cancelled", EXPIRED: "execution_failed",
};

/** One assistant reply: the result itself (plain text, never HTML), what the outcome was, and what is needed or suggested next. */
export function AssistantMessage({ message, latest = false, sending = false, onSend, onExecutionChange }: Props) {
  const { copied, copy } = useCopy();
  const streaming = message.status === "streaming";
  const waiting = streaming && message.content === "";
  const follow = message.followUp;
  const asking = !!follow && follow.questions.length > 0;
  const execution = message.execution;
  const showExecutionCard = !streaming && !!execution && (execution.status === "AWAITING_CONFIRMATION" || message.executionStatus === "awaiting_confirmation");
  // The full text (kept for the history and Copy) repeats what the cards show, so the bubble shows a short lead-in instead:
  // the questions' lead while a form asks for details, and one line while the confirmation card lists the steps (none once decided: the card says what happened).
  const text = streaming ? message.content
    : showExecutionCard ? (execution!.status === "AWAITING_CONFIRMATION" ? "This needs your confirmation before I go ahead." : "")
    : asking && follow?.lead ? follow.lead : message.content;
  const status = showExecutionCard ? EXECUTION_TO_STATUS[execution!.status] ?? message.executionStatus : message.executionStatus;
  const outcome = !streaming && status ? OUTCOME[status] : undefined;

  return (
    <article className="flex gap-3" aria-label="Assistant message" aria-busy={streaming}>
      <span className="mt-1 flex size-8 shrink-0 items-center justify-center gold-gradient rounded-full text-charcoal shadow-xs" aria-hidden>
        <Sparkles className="size-4" />
      </span>
      <div className="min-w-0 max-w-3xl flex-1">
        <div className="rounded-2xl rounded-tl-sm border bg-card px-4 py-3 shadow-xs">
          {outcome && (
            <Badge variant={outcome.variant} className="mb-2"><outcome.icon className="size-3" aria-hidden />{outcome.label}</Badge>
          )}
          {waiting ? (
            <TypingIndicator />
          ) : (
            // Plain text with preserved line breaks: model output is never injected as HTML.
            text && <p className="text-[15px] leading-relaxed break-words whitespace-pre-wrap">{streaming ? text : <LinkifiedText text={text} />}</p>
          )}
          {showExecutionCard && execution && <ExecutionCard execution={execution} onChange={(next) => onExecutionChange?.(message.id, next)} />}
          {!streaming && follow && (
            <FollowUpCard followUp={follow} interactive={latest && !!onSend} disabled={sending} onSend={(t) => onSend?.(t)} />
          )}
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
