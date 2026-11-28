"use client";

import { useState } from "react";
import { Info, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { EmptyState, ErrorState, errorMessage, LoadingBlock, Notes, Spinner } from "@/components/finance/ui-states";
import { useMailActivity } from "@/components/email/mail-activity";
import { ConvertDialogContent, type Convert } from "@/components/email/action-items-dialogs";
import { ActionItemCard, type ItemAction } from "@/components/email/action-items-card";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { useAsync } from "@/hooks/use-async";
import { actionItemToEvent, dismissActionItem, listActionItems } from "@/services/email";
import type { ActionItem, ActionStatus } from "@/types/email";

const FILTERS: { id: ActionStatus; label: string; empty: string }[] = [
  { id: "open", label: "Open", empty: "No open action items" },
  { id: "converted", label: "Converted", empty: "Nothing converted yet" },
  { id: "dismissed", label: "Dismissed", empty: "Nothing dismissed" },
];

export function ActionItemsTab() {
  const [status, setStatus] = useState<ActionStatus>("open");
  const { scanning, lastScan, actionsVersion, rescan, refreshCounts } = useMailActivity();
  const { data, error, loading, reload } = useAsync((signal) => listActionItems({ status }, signal), [status, actionsVersion]); // reloads when the automatic check finds new items
  const [convert, setConvert] = useState<Convert | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [eventMessage, setEventMessage] = useState<string | null>(null);

  async function onAction(action: ItemAction, item: ActionItem) {
    if (action === "task" || action === "reminder") { setConvert({ kind: action, item }); return; }
    setBusy(item.id);
    try {
      if (action === "dismiss") {
        await dismissActionItem(item.id);
        toast.success("Action item dismissed.");
        reload();
        refreshCounts();
      } else {
        await actionItemToEvent(item.id);
      }
    } catch (e) {
      // To-event always fails: no calendar is connected. The server's message is shown as is.
      if (action === "event") setEventMessage(errorMessage(e));
      else toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  const items = data?.items ?? [];
  const current = FILTERS.find((f) => f.id === status)!;
  return (
    <div className="space-y-4">
      <p className="flex gap-2 rounded-lg bg-muted/50 p-3 text-sm text-muted-foreground">
        <Info className="mt-0.5 size-4 shrink-0" aria-hidden />
        Your emails are checked for action items automatically: each email once, and a conversation again only when a new email arrives in it. These are suggestions;
        nothing becomes a task or a reminder unless you click it.
      </p>
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground" aria-live="polite">
        <span>
          {scanning ? <Spinner label="Checking your recent emails for action items" />
            : lastScan ? `Last check: ${lastScan.checked} conversation${lastScan.checked === 1 ? "" : "s"} checked${lastScan.new ? `, ${lastScan.new} new action item${lastScan.new === 1 ? "" : "s"} found` : ", nothing new"}${lastScan.remaining ? `; ${lastScan.remaining} more will be checked next time` : ""}${lastScan.failed ? `; ${lastScan.failed} could not be checked and will be retried` : ""}.`
            : "Your recent emails are checked automatically."}
        </span>
        <Button type="button" size="sm" variant="ghost" disabled={scanning} onClick={rescan}><RefreshCw />Check now</Button>
      </div>
      <div role="group" aria-label="Filter by status" className="flex gap-2">
        {FILTERS.map((f) => <Button key={f.id} type="button" size="sm" variant={status === f.id ? "default" : "outline"} aria-pressed={status === f.id} onClick={() => setStatus(f.id)}>{f.label}</Button>)}
      </div>
      {eventMessage && (
        <div role="alert" className="flex items-start gap-3 rounded-xl border p-4 text-sm bg-card shadow-xs">
          <Info className="mt-0.5 size-4 shrink-0" aria-hidden />
          <p className="flex-1">{eventMessage}</p>
          <Button type="button" size="sm" variant="ghost" onClick={() => setEventMessage(null)}>Dismiss</Button>
        </div>
      )}
      {loading && !data ? <LoadingBlock label="Loading action items" />
        : error && !data ? <ErrorState error={error} onRetry={reload} />
        : loading ? <LoadingBlock label="Loading action items" />
        : items.length === 0 ? <EmptyState title={current.empty} hint={status === "open" ? (scanning ? "Checking your recent emails now." : "None of your recent emails asks you to do anything.") : undefined} />
        : (
          <>
            {error && <ErrorState error={error} onRetry={reload} />}
            <ul className="space-y-3" aria-label={`${current.label} action items`}>
              {items.map((it) => <ActionItemCard key={it.id} item={it} busy={busy} onAction={onAction} />)}
            </ul>
          </>
        )}
      {data && <Notes notes={[data.note]} />}
      <Dialog open={convert !== null} onOpenChange={(open) => { if (!open) setConvert(null); }}>
        {convert && <ConvertDialogContent convert={convert} onClose={() => setConvert(null)} onDone={() => { setConvert(null); reload(); refreshCounts(); }} />}
      </Dialog>
    </div>
  );
}
