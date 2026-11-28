"use client";

import { Paperclip, Star } from "lucide-react";
import { ClassBadges } from "@/components/email/mail-labels";
import { listDate, senderName } from "@/lib/email-body";
import { cn } from "@/lib/utils";
import type { Classified, MessageSummary } from "@/types/email";

/**
 * Gmail-style inbox list: one dense row per message (star, sender, subject - snippet, attachment, time). Unread rows are bold on a lighter
 * background, read rows are shaded. Every row is a real button, so it works with the keyboard. Mail text is rendered as plain text.
 */
export function MailList({ items, labels, onOpen }: { items: MessageSummary[]; labels: Record<string, Classified>; onOpen: (m: MessageSummary) => void }) {
  return (
    <ul aria-label="Messages" className="divide-y">
      {items.map((m) => (
        <li key={m.id}>
          <button type="button" onClick={() => onOpen(m)}
                  className={cn("group flex w-full flex-col gap-0.5 px-4 py-2.5 text-left outline-none transition-shadow hover:z-10 hover:shadow-[0_1px_4px_rgba(0,0,0,0.25)] focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring md:flex-row md:items-center md:gap-3 md:py-2",
                    m.unread ? "bg-card font-semibold" : "bg-muted/30")}>
            <span className="flex items-center gap-3 md:w-60 md:shrink-0">
              <Star className={cn("size-4 shrink-0", m.starred ? "fill-amber-400 text-amber-400" : "text-muted-foreground/50")} aria-hidden />
              {m.starred && <span className="sr-only">Starred. </span>}
              {m.unread && <span className="sr-only">Unread. </span>}
              <span className="min-w-0 flex-1 truncate text-sm">{senderName(m.sender)}</span>
              <span className="shrink-0 text-xs text-muted-foreground md:hidden">{listDate(m.date)}</span>
            </span>
            <span className="min-w-0 flex-1 truncate pl-7 text-sm md:pl-0">
              <span>{m.subject || "(no subject)"}</span>
              {m.snippet && <span className="font-normal text-muted-foreground"> &ndash; {m.snippet}</span>}
            </span>
            {labels[m.id] && <span className="pl-7 md:pl-0"><ClassBadges item={labels[m.id]} /></span>}
            <span className="hidden shrink-0 items-center gap-2 text-xs md:flex">
              {m.has_attachments && <Paperclip className="size-3.5 text-muted-foreground" aria-label="Has attachment" />}
              <span className={cn("w-16 text-right", m.unread ? "font-semibold" : "font-normal text-muted-foreground")}>{listDate(m.date)}</span>
            </span>
            {m.has_attachments && <span className="pl-7 text-xs font-normal text-muted-foreground md:hidden"><Paperclip className="mr-1 inline size-3" aria-hidden />Attachment</span>}
          </button>
        </li>
      ))}
    </ul>
  );
}
