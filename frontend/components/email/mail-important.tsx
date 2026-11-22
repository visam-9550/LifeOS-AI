"use client";

import { useState } from "react";
import { EmptyState, LoadingBlock, Notes } from "@/components/finance/ui-states";
import { ToolbarSelect } from "@/components/finance/fields";
import { ClassBadges } from "@/components/email/mail-labels";
import { MailError } from "@/components/email/mail-error";
import { useAsync } from "@/hooks/use-async";
import { importantMail } from "@/services/email";

const DAYS = [{ value: "3", label: "Last 3 days" }, { value: "7", label: "Last 7 days" }, { value: "14", label: "Last 14 days" }, { value: "30", label: "Last 30 days" }];

/** Important mail from GET /important: a bounded scan of recent messages. Labels only; nothing changes in the mailbox. */
export function MailImportant({ accountId, onOpen }: { accountId: string; onOpen: (threadId: string) => void }) {
  const [days, setDays] = useState("7");
  const { data, error, loading, reload } = useAsync((signal) => importantMail({ days: Number(days), limit: 10, accountId: accountId || undefined }, signal), [days, accountId]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <ToolbarSelect label="Period" value={days} onChange={(e) => setDays(e.target.value)} options={DAYS} />
        <p className="text-xs text-muted-foreground">Chosen from your most recent messages only (a bounded scan), not your whole mailbox.</p>
      </div>
      {loading ? <LoadingBlock label="Scanning recent mail" lines={4} />
        : error ? <MailError error={error} onRetry={reload} />
        : !data || data.items.length === 0 ? <EmptyState title="Nothing important found" hint={data ? `${data.scanned} recent messages were checked.` : undefined} />
        : (
          <>
            <ul className="divide-y rounded-xl border" aria-label="Important messages">
              {data.items.map((m) => (
                <li key={m.message_id}>
                  <button type="button" onClick={() => onOpen(m.thread_id)} className="flex w-full flex-col gap-1.5 p-3 text-left outline-none hover:bg-accent/50 focus-visible:ring-2 focus-visible:ring-ring">
                    <span className="truncate text-sm font-medium">{m.subject || "(no subject)"}</span>
                    <span className="truncate text-xs text-muted-foreground">{m.sender ?? "Unknown sender"}</span>
                    <ClassBadges item={m} />
                    {m.reason && <span className="text-xs text-muted-foreground">Why: {m.reason}</span>}
                  </button>
                </li>
              ))}
            </ul>
            <p className="text-xs text-muted-foreground" role="status">
              {data.scanned} recent messages scanned{data.more_exist ? "; older messages were not checked." : "."}
            </p>
            <Notes notes={[data.note]} />
          </>
        )}
    </div>
  );
}
