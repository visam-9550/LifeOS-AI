"use client";

import { useRef } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { AccountsTab } from "@/components/email/accounts-tab";
import { ActionItemsTab } from "@/components/email/action-items-tab";
import { DraftsTab } from "@/components/email/drafts-tab";
import { FollowUpsTab } from "@/components/email/follow-ups-tab";
import { InsightsTab } from "@/components/email/insights-tab";
import { formatCount, MailActivityProvider, useMailActivity } from "@/components/email/mail-activity";
import { MailTab } from "@/components/email/mail-tab";
import { cn } from "@/lib/utils";

// 15 product sections grouped into 6 tabs:
// Accounts = connection + status; Mail = search, inbox listing, important mail, thread viewer, AI summary; Actions = extracted action items;
// Drafts = editor, tone, preview, send confirmation, draft management, sent/failed states; Follow-ups = follow-up tracking; Insights = insights + execution history.
const TABS = [
  { id: "accounts", label: "Accounts", Panel: AccountsTab },
  { id: "mail", label: "Mail", Panel: MailTab },
  { id: "actions", label: "Action items", Panel: ActionItemsTab },
  { id: "drafts", label: "Drafts", Panel: DraftsTab },
  { id: "follow-ups", label: "Follow-ups", Panel: FollowUpsTab },
  { id: "insights", label: "Insights & history", Panel: InsightsTab },
] as const;

export function EmailWorkspace() {
  return <MailActivityProvider><Workspace /></MailActivityProvider>;
}

/** The number shown on a tab, and what it means (read by screen readers and shown as a tooltip). */
function useTabCounts(): Record<string, { value: number | null | undefined; label: string }> {
  const { counts } = useMailActivity();
  return {
    mail: { value: counts?.mailbox.inbox_unread, label: "unread in your inbox" },
    actions: { value: counts?.action_items, label: "open action items" },
    drafts: { value: counts?.drafts, label: "drafts not sent yet" },
    "follow-ups": { value: counts?.follow_ups, label: "conversations waiting for a reply" },
  };
}

function Workspace() {
  const router = useRouter();
  const tabCounts = useTabCounts();
  const { refreshCounts } = useMailActivity();
  const params = useSearchParams();
  const list = useRef<HTMLDivElement>(null);
  const active = TABS.find((t) => t.id === params.get("tab")) ?? TABS[0];

  function select(id: string) {
    refreshCounts(); // drafts sent, items converted or mail read elsewhere: the numbers catch up whenever you switch tabs
    router.replace(id === "accounts" ? "/email" : `/email?tab=${id}`, { scroll: false });
  }

  function onKeyDown(event: React.KeyboardEvent, index: number) {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!step && event.key !== "Home" && event.key !== "End") return;
    event.preventDefault();
    const next = event.key === "Home" ? 0 : event.key === "End" ? TABS.length - 1 : (index + step + TABS.length) % TABS.length;
    select(TABS[next].id);
    list.current?.querySelectorAll<HTMLElement>('[role="tab"]')[next]?.focus();
  }

  return (
    <div className="mx-auto max-w-[1500px] space-y-5 p-3 sm:p-6">
      <header className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Email</h1>
        <p className="text-sm text-muted-foreground">
          Mail is read from your connected account and summaries quote the real messages. AI only writes drafts: nothing is sent until you confirm the exact content.
        </p>
      </header>

      <div ref={list} role="tablist" aria-label="Email sections" className="flex gap-1 overflow-x-auto border-b">
        {TABS.map((tab, i) => (
          <button key={tab.id} id={`tab-${tab.id}`} role="tab" type="button" aria-selected={tab.id === active.id} aria-controls={`panel-${tab.id}`}
                  tabIndex={tab.id === active.id ? 0 : -1} onClick={() => select(tab.id)} onKeyDown={(e) => onKeyDown(e, i)}
                  className={cn("-mb-px shrink-0 border-b-2 px-3 py-2 text-sm font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
                    tab.id === active.id ? "border-primary text-foreground" : "border-transparent text-muted-foreground hover:text-foreground")}>
            {tab.label}
            {!!tabCounts[tab.id]?.value && (
              <span title={`${tabCounts[tab.id].value} ${tabCounts[tab.id].label}`} className="ml-1.5 rounded-full bg-primary/15 px-1.5 py-0.5 text-[11px] font-semibold tabular-nums text-foreground">
                {formatCount(tabCounts[tab.id].value)}<span className="sr-only"> {tabCounts[tab.id].label}</span>
              </span>
            )}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`panel-${active.id}`} aria-labelledby={`tab-${active.id}`} tabIndex={0} className="outline-none">
        <active.Panel />
      </div>
    </div>
  );
}
