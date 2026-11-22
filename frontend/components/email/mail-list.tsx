"use client";

import { Paperclip, Star } from "lucide-react";
import { ClassBadges } from "@/components/email/mail-labels";
import { formatDay } from "@/lib/email-format";
import { cn } from "@/lib/utils";
import type { Classified, MessageSummary } from "@/types/email";

/** Inbox-style list. Every row is a real button (keyboard operable). Mail text is rendered as plain text. */
export function MailList({ items, labels, onOpen }: { items: MessageSummary[]; labels: Record<string, Classified>; onOpen: (m: MessageSummary) => void }) {
  return (
    <ul className="divide-y rounded-xl border" aria-label="Messages">
      {items.map((m) => (
        <li key={m.id}>
          <button type="button" onClick={() => onOpen(m)} className="flex w-full flex-col gap-1 p-3 text-left outline-none hover:bg-accent/50 focus-visible:ring-2 focus-visible:ring-ring">
            <span className="flex items-baseline justify-between gap-3">
              <span className={cn("truncate text-sm", m.unread && "font-semibold")}>
                {m.unread && <span className="mr-1.5 rounded bg-primary px-1 text-[10px] font-medium text-primary-foreground">Unread</span>}
                {m.sender?.name || m.sender?.email || "Unknown sender"}
              </span>
              <span className="flex shrink-0 items-center gap-2 text-xs text-muted-foreground">
                {m.starred && <span className="inline-flex items-center gap-1"><Star className="size-3.5" aria-hidden />Starred</span>}
                {m.has_attachments && <span className="inline-flex items-center gap-1"><Paperclip className="size-3.5" aria-hidden />Attachment</span>}
                {formatDay(m.date)}
              </span>
            </span>
            <span className={cn("truncate text-sm", m.unread ? "font-medium" : "")}>{m.subject || "(no subject)"}</span>
            {m.snippet && <span className="line-clamp-2 text-xs text-muted-foreground">{m.snippet}</span>}
            {labels[m.id] && <ClassBadges item={labels[m.id]} />}
          </button>
        </li>
      ))}
    </ul>
  );
}
