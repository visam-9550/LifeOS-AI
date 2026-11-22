"use client";

import { useState } from "react";
import { Info } from "lucide-react";
import { toast } from "sonner";
import { EmptyState, ErrorState, errorMessage, LoadingBlock, Notes } from "@/components/finance/ui-states";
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
  const { data, error, loading, reload } = useAsync((signal) => listActionItems({ status }, signal), [status]);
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
        These are suggestions found in your mail. Nothing becomes a task or a reminder unless you click it. Open a conversation in the Mail tab and choose &ldquo;Find action items&rdquo; to add more.
      </p>
      <div role="group" aria-label="Filter by status" className="flex gap-2">
        {FILTERS.map((f) => <Button key={f.id} type="button" size="sm" variant={status === f.id ? "default" : "outline"} aria-pressed={status === f.id} onClick={() => setStatus(f.id)}>{f.label}</Button>)}
      </div>
      {eventMessage && (
        <div role="alert" className="flex items-start gap-3 rounded-xl border p-4 text-sm">
          <Info className="mt-0.5 size-4 shrink-0" aria-hidden />
          <p className="flex-1">{eventMessage}</p>
          <Button type="button" size="sm" variant="ghost" onClick={() => setEventMessage(null)}>Dismiss</Button>
        </div>
      )}
      {loading && !data ? <LoadingBlock label="Loading action items" />
        : error && !data ? <ErrorState error={error} onRetry={reload} />
        : loading ? <LoadingBlock label="Loading action items" />
        : items.length === 0 ? <EmptyState title={current.empty} hint={status === "open" ? "Action items appear here after you ask for them in a conversation." : undefined} />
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
        {convert && <ConvertDialogContent convert={convert} onClose={() => setConvert(null)} onDone={() => { setConvert(null); reload(); }} />}
      </Dialog>
    </div>
  );
}
