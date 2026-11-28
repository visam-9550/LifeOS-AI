"use client";

import { useState } from "react";
import Link from "next/link";
import { AlarmClock, AlertTriangle, Bell, ExternalLink, PenLine } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FollowUpDraftDialog, RemindDialog } from "@/components/email/follow-ups-dialogs";
import { ToolbarSelect } from "@/components/finance/fields";
import { EmptyState, ErrorState, LoadingBlock, Notes, SectionCard } from "@/components/finance/ui-states";
import { useAsync } from "@/hooks/use-async";
import { formatWhen } from "@/lib/email-drafts-helpers";
import { getFollowUps } from "@/services/email-drafts";
import type { FollowUpItem } from "@/types/email-drafts";

const DAYS = [3, 7, 14, 30, 60].map((d) => ({ value: String(d), label: `Older than ${d} days` }));

function FollowUpList({ title, description, items, empty, onDraft, onRemind }: {
  title: string; description: string; items: FollowUpItem[]; empty: string; onDraft: (i: FollowUpItem) => void; onRemind: (i: FollowUpItem) => void;
}) {
  return (
    <SectionCard title={title} description={description}>
      {items.length === 0 ? <p className="text-sm text-muted-foreground">{empty}</p> : (
        <ul className="divide-y rounded-xl border bg-card shadow-xs">
          {items.map((i) => (
            <li key={i.thread_id} className="space-y-2 p-3 text-sm">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <p className="min-w-0 break-words font-medium">{i.subject || "(no subject)"}</p>
                <p className="shrink-0 tabular-nums text-muted-foreground">{i.days_waiting} {i.days_waiting === 1 ? "day" : "days"} waiting</p>
              </div>
              <p className="text-xs text-muted-foreground">{i.other_party ? `With ${i.other_party}` : "Other party unknown"}{i.last_message_date ? ` · last message ${formatWhen(i.last_message_date)}` : ""}</p>
              {i.snippet && <p className="line-clamp-2 break-words text-muted-foreground">{i.snippet}</p>}
              {i.has_reminder && <p className="flex items-center gap-1.5 text-xs font-medium"><AlarmClock className="size-3.5" aria-hidden />Reminder set</p>}
              <div className="flex flex-wrap gap-2">
                <Button asChild size="sm" variant="outline"><Link href={`/email?tab=mail&thread=${encodeURIComponent(i.thread_id)}`}><ExternalLink />Open conversation</Link></Button>
                <Button type="button" size="sm" variant="outline" onClick={() => onDraft(i)}><PenLine />Draft a follow-up</Button>
                <Button type="button" size="sm" variant="outline" onClick={() => onRemind(i)}><Bell />Remind me</Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </SectionCard>
  );
}

export function FollowUpsTab() {
  const [days, setDays] = useState(7);
  const [drafting, setDrafting] = useState<FollowUpItem | null>(null);
  const [reminding, setReminding] = useState<FollowUpItem | null>(null);
  const data = useAsync((signal) => getFollowUps(days, signal), [days]);
  const f = data.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <ToolbarSelect label="Show conversations waiting" value={String(days)} onChange={(e) => setDays(Number(e.target.value))} options={DAYS} />
        <p className="text-sm text-muted-foreground">Conversations that have been waiting at least this long.</p>
      </div>

      <div aria-live="polite">
        {data.loading && !f ? <LoadingBlock label="Looking through your recent conversations" lines={4} /> : data.error && !f ? <ErrorState error={data.error} onRetry={data.reload} /> : null}
      </div>
      {data.error && f && <ErrorState error={data.error} onRetry={data.reload} />}

      {f && (
        <>
          <p className="text-sm text-muted-foreground" role="status">
            Checked {f.scanned_threads} recent {f.scanned_threads === 1 ? "conversation" : "conversations"} in {f.account}.
            {f.more_exist ? " This is a bounded scan: more conversations exist that were not checked, so these lists may be incomplete." : ""}
          </p>
          <FollowUpList title="Waiting for your reply" description="The other person wrote last." items={f.awaiting_your_reply} empty="Nobody is waiting for a reply from you in this period."
                        onDraft={setDrafting} onRemind={setReminding} />
          <FollowUpList title="Waiting for their reply" description="You wrote last, with a question or request." items={f.awaiting_their_reply} empty="You are not waiting for anyone in this period."
                        onDraft={setDrafting} onRemind={setReminding} />
          <SectionCard title="Things you promised" description="Open commitments found in your conversations.">
            {f.your_open_commitments.length === 0 ? <EmptyState title="No open commitments" hint="Commitments appear here after action items are extracted from a conversation." /> : (
              <ul className="divide-y rounded-xl border bg-card shadow-xs">
                {f.your_open_commitments.map((c) => (
                  <li key={c.id} className="space-y-1.5 p-3 text-sm">
                    <p className="break-words">{c.text}</p>
                    <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
                      {c.overdue && <span className="inline-flex items-center gap-1 font-semibold text-destructive"><AlertTriangle className="size-3.5" aria-hidden />Overdue</span>}
                      {(c.deadline_date || c.deadline_text) && <span>Due {c.deadline_date ?? c.deadline_text}</span>}
                      <Link href={`/email?tab=mail&thread=${encodeURIComponent(c.thread_id)}`} className="font-medium underline">Open conversation</Link>
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </SectionCard>
          <Notes notes={[f.note]} />
        </>
      )}

      {drafting && <FollowUpDraftDialog item={drafting} onClose={() => setDrafting(null)} />}
      {reminding && <RemindDialog item={reminding} onClose={() => setReminding(null)} onDone={data.reload} />}
    </div>
  );
}
