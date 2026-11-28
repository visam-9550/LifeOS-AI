"use client";

import Link from "next/link";
import { AlertCircle, FileText, Inbox, Mails, MailOpen, Paperclip, Pencil, Send, Star, type LucideIcon } from "lucide-react";
import { formatCount, useMailActivity } from "@/components/email/mail-activity";
import { Button } from "@/components/ui/button";
import { EMPTY_FILTERS } from "@/lib/email-query";
import { cn } from "@/lib/utils";
import type { SearchFilters } from "@/types/email";

export type MailNavKey = "all" | "inbox" | "starred" | "unread" | "attachments" | "sent" | "drafts" | "important";

const ITEMS: { key: MailNavKey; label: string; Icon: LucideIcon }[] = [
  { key: "all", label: "All mail", Icon: Mails },
  { key: "inbox", label: "Inbox", Icon: Inbox },
  { key: "starred", label: "Starred", Icon: Star },
  { key: "unread", label: "Unread", Icon: MailOpen },
  { key: "attachments", label: "Attachments", Icon: Paperclip },
  { key: "sent", label: "Sent", Icon: Send },
  { key: "drafts", label: "Drafts", Icon: FileText },
  { key: "important", label: "Important (AI)", Icon: AlertCircle },
];

/** The filters a folder stands for. */
export function presetFor(key: Exclude<MailNavKey, "important">, accountId: string): SearchFilters {
  const base = { ...EMPTY_FILTERS, account_id: accountId };
  switch (key) {
    case "all": return { ...base, folder: "anywhere" };
    case "starred": return { ...base, folder: "anywhere", starred: true };
    case "unread": return { ...base, unread: true };
    case "attachments": return { ...base, has_attachment: true };
    case "sent": return { ...base, folder: "sent" };
    case "drafts": return { ...base, folder: "drafts" };
    default: return base;
  }
}

/** Which folder the applied filters amount to (so the right one is highlighted even after an advanced search). */
export function activeNav(f: SearchFilters, important: boolean): MailNavKey | null {
  if (important) return "important";
  const plain = !f.q && !f.sender && !f.recipient && !f.subject && !f.after && !f.before;
  if (!plain) return null;
  if (f.starred && !f.unread && !f.has_attachment) return "starred";
  if (f.unread && !f.starred && !f.has_attachment && f.folder === "inbox") return "unread";
  if (f.has_attachment && !f.starred && !f.unread && f.folder === "inbox") return "attachments";
  if (!f.starred && !f.unread && !f.has_attachment) return f.folder === "sent" ? "sent" : f.folder === "drafts" ? "drafts" : f.folder === "inbox" ? "inbox" : "all";
  return null;
}

/** Gmail's own exact totals for the folders; Important (AI) counts the important emails that match your preferences. Attachments has no total. */
function useNavCounts(): Partial<Record<MailNavKey, number | null | undefined>> {
  const { counts } = useMailActivity();
  const m = counts?.mailbox ?? {};
  return { all: m.all_mail, inbox: m.inbox, starred: m.starred, unread: m.inbox_unread, sent: m.sent, drafts: m.drafts, important: counts?.important };
}

/** Gmail's left rail: Compose, then the folders with their counts. On a phone it becomes a row of chips. */
export function MailNav({ active, onPick }: { active: MailNavKey | null; onPick: (key: MailNavKey) => void }) {
  const numbers = useNavCounts();
  return (
    <nav aria-label="Mail folders" className="flex shrink-0 gap-1 overflow-x-auto border-b p-2 md:w-56 md:flex-col md:overflow-visible md:border-b-0 md:border-r md:p-3">
      <Button asChild className="mb-0 shrink-0 rounded-2xl md:mb-2 md:h-12 md:justify-start md:px-5 md:text-sm">
        <Link href="/email?tab=drafts"><Pencil />Compose</Link>
      </Button>
      {ITEMS.map(({ key, label, Icon }) => (
        <button key={key} type="button" aria-current={active === key ? "page" : undefined} onClick={() => onPick(key)}
                className={cn("flex shrink-0 items-center gap-3 rounded-full px-4 py-2 text-sm outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring md:w-full md:rounded-l-none md:rounded-r-full",
                  active === key ? "bg-primary/15 font-semibold text-foreground" : "text-muted-foreground hover:bg-accent hover:text-foreground")}>
          <Icon className="size-4 shrink-0" aria-hidden />{label}
          {numbers[key] !== undefined && numbers[key] !== null && (
            <span className={cn("ml-auto pl-2 text-xs tabular-nums", key === "unread" && numbers[key] ? "font-semibold text-foreground" : "font-normal text-muted-foreground")}>
              {formatCount(numbers[key])}<span className="sr-only"> emails</span>
            </span>
          )}
        </button>
      ))}
    </nav>
  );
}
