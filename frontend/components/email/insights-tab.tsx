"use client";

import { useState } from "react";
import { Columns, CountBars } from "@/components/email/insights-charts";
import { ExecutionHistory } from "@/components/email/insights-history";
import { ToolbarSelect } from "@/components/finance/fields";
import { EmptyState, ErrorState, LoadingBlock, Notes, SectionCard } from "@/components/finance/ui-states";
import { useAsync } from "@/hooks/use-async";
import { dayPoints, humanize, sortedEntries, weekdayPoints } from "@/lib/email-drafts-insights";
import { getInsights } from "@/services/email-drafts";
import type { Insights } from "@/types/email-drafts";

const RANGES = [7, 30, 90].map((d) => ({ value: String(d), label: `Last ${d} days` }));

function Stat({ label, value, note }: { label: string; value: string | number; note?: string }) {
  return (
    <div className="rounded-xl border p-4 bg-card shadow-xs">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-2xl font-semibold tabular-nums">{value}</dd>
      {note && <p className="mt-1 text-xs text-muted-foreground">{note}</p>}
    </div>
  );
}

function Counts({ title, counts }: { title: string; counts: Record<string, number> }) {
  const rows = sortedEntries(counts).map(([k, v]) => ({ label: humanize(k), value: v }));
  return (
    <div className="space-y-2">
      <h3 className="text-sm font-semibold">{title}</h3>
      {rows.length ? <CountBars rows={rows} caption={title} unit="messages" /> : <p className="text-sm text-muted-foreground">Nothing yet.</p>}
    </div>
  );
}

function InsightsBody({ d }: { d: Insights }) {
  const week = weekdayPoints(d.by_weekday);
  const days = dayPoints(d.by_day);
  return (
    <div className="space-y-6">
      <p role="status" className="text-sm text-muted-foreground">
        Counted from {d.scanned} {d.scanned === 1 ? "message" : "messages"} in {d.account} over the last {d.days} days.
        {d.more_exist ? " This is a bounded scan: more messages exist that were not counted, so the figures cover only the newest ones." : ""}
      </p>
      {d.scanned === 0 ? <EmptyState title="No messages in this period" hint="Try a longer range." /> : (
        <>
          <dl className="grid gap-3 sm:grid-cols-3">
            <Stat label="Messages scanned" value={d.scanned} />
            <Stat label="Unread" value={d.unread} />
            <Stat label="With attachments (provider's estimate)" value={d.with_attachments_estimate ?? "Not available"} note="Your mail provider's own estimate: LifeOS cannot see attachments in a metadata search." />
          </dl>
          <div className="grid gap-6 lg:grid-cols-2">
            <SectionCard title="Top senders">
              {d.top_senders.length ? <CountBars caption="Top senders by number of messages" rows={d.top_senders.map((s) => ({ label: s.name || s.email, value: s.messages, detail: s.name ? s.email : undefined }))} />
                : <p className="text-sm text-muted-foreground">No senders to show.</p>}
            </SectionCard>
            <SectionCard title="Volume by weekday"><Columns points={week} caption="Messages by weekday" firstHeader="Weekday" /></SectionCard>
          </div>
          <SectionCard title="Volume by day">
            {days.length ? <Columns points={days} caption="Messages by day" firstHeader="Date" /> : <p className="text-sm text-muted-foreground">No daily figures.</p>}
          </SectionCard>
          <SectionCard title="Category and priority" description={`Only the ${d.classified} ${d.classified === 1 ? "message" : "messages"} already classified are included, not everything scanned.`}>
            {d.classified === 0 ? <p className="text-sm text-muted-foreground">No messages have been classified yet. Classify messages in the Mail tab to see a breakdown.</p> : (
              <div className="grid gap-6 sm:grid-cols-2"><Counts title="By category" counts={d.by_category} /><Counts title="By priority" counts={d.by_priority} /></div>
            )}
          </SectionCard>
          <SectionCard title="Your drafts and action items" description="From your LifeOS records.">
            <div className="grid gap-6 sm:grid-cols-2">
              <Counts title="Drafts by status" counts={d.drafts} />
              <Counts title="Action items by status" counts={d.action_items} />
            </div>
          </SectionCard>
        </>
      )}
      <Notes notes={[d.note]} />
    </div>
  );
}

export function InsightsTab() {
  const [days, setDays] = useState(30);
  const data = useAsync((signal) => getInsights(days, signal), [days]);
  return (
    <div className="space-y-8">
      <div className="space-y-4">
        <ToolbarSelect label="Time range" value={String(days)} onChange={(e) => setDays(Number(e.target.value))} options={RANGES} />
        <div aria-live="polite">
          {data.loading && !data.data ? <LoadingBlock label="Counting your mail" lines={4} /> : data.error && !data.data ? <ErrorState error={data.error} onRetry={data.reload} /> : null}
        </div>
        {data.error && data.data && <ErrorState error={data.error} onRetry={data.reload} />}
        {data.data && <InsightsBody d={data.data} />}
      </div>
      <ExecutionHistory />
    </div>
  );
}
