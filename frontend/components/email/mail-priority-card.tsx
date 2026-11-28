"use client";

import { useState } from "react";
import { CalendarClock, EyeOff, ExternalLink, Lightbulb, RotateCcw, Star, ThumbsDown, ThumbsUp } from "lucide-react";
import { ToolbarSelect } from "@/components/finance/fields";
import { Spinner } from "@/components/finance/ui-states";
import { MailAvatar } from "@/components/email/mail-avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { listDate, senderName } from "@/lib/email-body";
import { ACTION_LABEL, categoryLabel, MAIL_TYPE_LABEL, PRIORITY_LABEL, PRIORITY_STYLE } from "@/lib/email-priority";
import { cn } from "@/lib/utils";
import { PRIORITIES, type FeedbackInput, type PrefOption, type PriorityResult } from "@/types/email-priority";

/** One email in the Important dashboard: who, what, why it matters, what to do, and the controls to correct the AI. Nothing here touches the mailbox. */
export function PriorityCard({ item, categories, onOpen, onFeedback }: {
  item: PriorityResult; categories: PrefOption[]; onOpen: (threadId: string) => void; onFeedback: (item: PriorityResult, input: Omit<FeedbackInput, "message_id">) => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const who = { email: item.sender_email ?? "", name: item.sender_name };
  const act = async (input: Omit<FeedbackInput, "message_id">) => {
    setBusy(true);
    try { await onFeedback(item, input); } finally { setBusy(false); }
  };
  const catOptions = categories.some((c) => c.key === item.category) ? categories : [...categories, { key: item.category, label: categoryLabel(item.category, categories) }];

  return (
    <li className={cn("space-y-3 rounded-2xl border bg-card p-4", item.dismissed && "opacity-60")} aria-label={`${PRIORITY_LABEL[item.priority]} priority: ${item.subject || "(no subject)"}`}>
      <div className="flex items-start gap-3">
        <MailAvatar address={item.sender_email ? who : null} />
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3">
            <p className="min-w-0 break-words text-sm"><span className="font-semibold">{senderName(item.sender_email ? who : null)}</span> {item.sender_email && <span className="break-all text-xs text-muted-foreground">&lt;{item.sender_email}&gt;</span>}</p>
            <span className="text-xs text-muted-foreground">{listDate(item.received_at)}</span>
          </div>
          <button type="button" onClick={() => onOpen(item.thread_id)} className="block max-w-full text-left text-base font-medium leading-snug outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring">
            {item.subject || "(no subject)"}
          </button>
          <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
            <span className={cn("inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium", PRIORITY_STYLE[item.priority])}>{PRIORITY_LABEL[item.priority]} priority</span>
            {item.sender_importance === "vip" && <Badge variant="outline" className="border-amber-500/50"><Star className="size-3 fill-amber-400 text-amber-400" aria-hidden />VIP sender</Badge>}
            {item.requires_action && <Badge variant="accent">{ACTION_LABEL[item.action_type] || "Needs action"}</Badge>}
            {item.deadline && <Badge variant="outline"><CalendarClock className="size-3" aria-hidden />Deadline: {item.deadline}</Badge>}
            <Badge variant="secondary" className="max-w-[16rem] truncate" title={categoryLabel(item.category, categories)}>{categoryLabel(item.category, categories)}</Badge>
            {MAIL_TYPE_LABEL[item.mail_type] && <Badge variant="outline" className="text-muted-foreground">{MAIL_TYPE_LABEL[item.mail_type]}</Badge>}
            {item.user_corrected && <Badge variant="outline">You corrected this</Badge>}
            {item.suspicious && <Badge variant="outline" className="border-destructive/50 text-destructive">Possibly suspicious</Badge>}
          </div>
        </div>
      </div>

      <div className="space-y-1.5 text-sm sm:pl-[3.25rem]">
        {item.summary && <p>{item.summary}</p>}
        {item.importance_reason && <p className="text-muted-foreground"><span className="font-medium text-foreground">Why it matters: </span>{item.importance_reason}</p>}
        {item.recommended_action && <p className="flex gap-1.5"><Lightbulb className="mt-0.5 size-4 shrink-0 text-gold-ink" aria-hidden /><span><span className="font-medium">Next step: </span>{item.recommended_action}</span></p>}
        {item.signals.length > 0 && <p className="text-xs text-muted-foreground">Based on your settings: {item.signals.join(" · ")}</p>}
      </div>

      <div className="flex flex-wrap items-center gap-2 border-t pt-3 sm:pl-[3.25rem]">
        <Button type="button" size="sm" onClick={() => onOpen(item.thread_id)}><ExternalLink />Open email</Button>
        {item.dismissed ? (
          <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => act({ action: "restore" })}><RotateCcw />Restore</Button>
        ) : (
          <>
            {item.is_important
              ? <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => act({ action: "mark_not_important" })}><ThumbsDown />Not important</Button>
              : <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => act({ action: "mark_important" })}><ThumbsUp />Important</Button>}
            <ToolbarSelect label={`Priority for ${item.subject || "this email"}`} value={item.priority} disabled={busy} className="h-8 text-xs"
                           onChange={(e) => act({ action: "change_priority", priority: e.target.value as PriorityResult["priority"] })}
                           options={PRIORITIES.map((p) => ({ value: p, label: `Priority: ${PRIORITY_LABEL[p]}` }))} />
            <ToolbarSelect label={`Category for ${item.subject || "this email"}`} value={item.category} disabled={busy} className="h-8 max-w-52 text-xs"
                           onChange={(e) => act({ action: "correct_category", category: e.target.value })} options={catOptions.map((c) => ({ value: c.key, label: c.label }))} />
            <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => act({ action: "dismiss" })}><EyeOff />Dismiss</Button>
          </>
        )}
        {busy && <Spinner label="Saving" />}
      </div>
    </li>
  );
}
