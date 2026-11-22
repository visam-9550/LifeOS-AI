"use client";

import Link from "next/link";
import { Bell, CalendarPlus, CheckSquare, Handshake, Lightbulb, MessageSquareReply, X } from "lucide-react";
import { Spinner } from "@/components/finance/ui-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatDay } from "@/lib/email-format";
import { cn } from "@/lib/utils";
import type { ActionItem } from "@/types/email";

const KINDS: Record<string, { label: string; hint: string; Icon: typeof Handshake; border: string }> = {
  commitment: { label: "Commitment", hint: "Someone promised to do this", Icon: Handshake, border: "border-l-4 border-l-primary" },
  request: { label: "Request", hint: "Someone asked for this", Icon: MessageSquareReply, border: "border-l-4 border-l-foreground/40 border-dashed" },
  suggestion: { label: "Suggestion", hint: "An idea, not a promise or an ask", Icon: Lightbulb, border: "border-l-4 border-l-muted-foreground/40 border-dotted" },
};
const DIRECTION: Record<string, string> = { mine: "You", theirs: "Them", unclear: "Not clear who" };

export type ItemAction = "task" | "reminder" | "dismiss" | "event";

export function ActionItemCard({ item, busy, onAction }: { item: ActionItem; busy: string | null; onAction: (action: ItemAction, item: ActionItem) => void }) {
  const kind = KINDS[item.kind] ?? { label: item.kind, hint: "", Icon: Lightbulb, border: "" };
  const working = busy === item.id;
  return (
    <li className={cn("space-y-3 rounded-xl border bg-card p-4 text-sm", kind.border, item.status === "dismissed" && "opacity-70")}>
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="secondary" title={kind.hint}><kind.Icon className="size-3" aria-hidden />{kind.label}</Badge>
        <Badge variant="outline">Who: {DIRECTION[item.direction] ?? item.direction}</Badge>
        {item.status !== "open" && <Badge variant="outline" className="capitalize">{item.status}</Badge>}
      </div>
      <p className="whitespace-pre-wrap break-words font-medium">{item.text}</p>
      <blockquote className="border-l-2 pl-2 text-xs italic text-muted-foreground whitespace-pre-wrap break-words">&ldquo;{item.quote}&rdquo;</blockquote>
      <dl className="grid gap-x-4 gap-y-1 text-xs sm:grid-cols-2">
        {item.deadline_text && (
          <div><dt className="inline text-muted-foreground">Deadline in the email: </dt><dd className="inline">{item.deadline_text}{item.deadline_date ? ` (${formatDay(item.deadline_date)})` : " (no exact date)"}</dd></div>
        )}
        {!item.deadline_text && item.deadline_date && <div><dt className="inline text-muted-foreground">Deadline: </dt><dd className="inline">{formatDay(item.deadline_date)}</dd></div>}
        {item.suggested_date_text && <div><dt className="inline text-muted-foreground">Suggested time: </dt><dd className="inline">{item.suggested_date_text}</dd></div>}
        {item.responsible && <div><dt className="inline text-muted-foreground">Responsible: </dt><dd className="inline">{item.responsible}</dd></div>}
        <div><dt className="inline text-muted-foreground">Found: </dt><dd className="inline">{formatDay(item.created_at)}</dd></div>
      </dl>
      <Link href={`/email?tab=mail&thread=${encodeURIComponent(item.thread_id)}`} className="inline-block text-xs font-medium underline">Open the conversation</Link>
      {item.status === "converted" && (
        <p className="rounded bg-muted/50 p-2 text-xs">
          {item.converted_to?.kind === "reminder" ? "Became a reminder in your Planner." : item.converted_to?.kind === "task" ? "Became a task in your Planner." : "Converted."}
        </p>
      )}
      {item.status === "open" && (
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" size="sm" variant="outline" disabled={working} onClick={() => onAction("task", item)}><CheckSquare />Make a task</Button>
          <Button type="button" size="sm" variant="outline" disabled={working} onClick={() => onAction("reminder", item)}><Bell />Set a reminder</Button>
          <Button type="button" size="sm" variant="outline" disabled={working} onClick={() => onAction("event", item)}><CalendarPlus />Calendar event</Button>
          <Button type="button" size="sm" variant="ghost" disabled={working} onClick={() => onAction("dismiss", item)}><X />Dismiss</Button>
          {working && <span aria-live="polite"><Spinner label="Working" /></span>}
        </div>
      )}
    </li>
  );
}
