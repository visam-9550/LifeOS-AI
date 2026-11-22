"use client";

import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DraftEditor } from "@/components/email/drafts-editor";
import { NewDraftDialog } from "@/components/email/drafts-new-dialog";
import { DraftBadges } from "@/components/email/drafts-shared";
import { ToolbarSelect } from "@/components/finance/fields";
import { EmptyState, ErrorState, LoadingBlock, Notes, SectionCard } from "@/components/finance/ui-states";
import { useAsync } from "@/hooks/use-async";
import { STATUS_FILTERS, formatWhen } from "@/lib/email-drafts-helpers";
import { cn } from "@/lib/utils";
import { listDrafts } from "@/services/email-drafts";
import type { Draft } from "@/types/email-drafts";

function recipients(d: Draft): string {
  const names = d.to.map((r) => r.name || r.email);
  return names.length ? `To ${names.slice(0, 2).join(", ")}${names.length > 2 ? ` +${names.length - 2}` : ""}` : "No recipient yet";
}

export function DraftsTab() {
  const router = useRouter();
  const params = useSearchParams();
  const selected = params.get("draft");
  const [status, setStatus] = useState("");
  const [creating, setCreating] = useState(false);
  const list = useAsync((signal) => listDrafts(status || undefined, signal), [status]);

  const open = (id: string | null) => router.replace(id ? `/email?tab=drafts&draft=${encodeURIComponent(id)}` : "/email?tab=drafts", { scroll: false });

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]">
      <SectionCard title="Drafts" description="AI only writes drafts. Nothing is sent until you confirm the exact content."
                   actions={<Button type="button" size="sm" onClick={() => setCreating(true)}><Plus />New draft</Button>}>
        <ToolbarSelect label="Filter drafts by status" value={status} onChange={(e) => setStatus(e.target.value)} options={STATUS_FILTERS} />
        <div aria-live="polite">
          {list.loading && !list.data ? <LoadingBlock label="Loading drafts" /> : list.error && !list.data ? <ErrorState error={list.error} onRetry={list.reload} /> : list.data && (
            list.data.items.length === 0 ? (
              <EmptyState title={status ? "No drafts with this status" : "No drafts yet"} hint="Write one yourself, or describe what you want and let AI draft it for you to review."
                          action={<Button type="button" size="sm" onClick={() => setCreating(true)}>New draft</Button>} />
            ) : (
              <ul className="space-y-2">
                {list.data.items.map((d) => (
                  <li key={d.id}>
                    <button type="button" aria-current={d.id === selected ? "true" : undefined} onClick={() => open(d.id)}
                            className={cn("w-full space-y-1.5 rounded-xl border p-3 text-left text-sm outline-none transition-colors hover:bg-muted/50 focus-visible:ring-2 focus-visible:ring-ring", d.id === selected && "border-primary bg-muted/40")}>
                      <span className="block truncate font-medium">{d.subject || "(no subject)"}</span>
                      <span className="block truncate text-xs text-muted-foreground">{recipients(d)} · {formatWhen(d.updated_at)}</span>
                      <DraftBadges draft={d} />
                    </button>
                  </li>
                ))}
              </ul>
            )
          )}
        </div>
        {list.data && <Notes notes={[list.data.note]} />}
        {list.error && list.data && <ErrorState error={list.error} onRetry={list.reload} />}
      </SectionCard>

      <SectionCard title={selected ? "Draft" : "Editor"}>
        {selected ? (
          <DraftEditor key={selected} draftId={selected} onChanged={() => list.reload()} onDeleted={() => { open(null); list.reload(); }} />
        ) : <EmptyState title="Choose a draft" hint="Pick a draft from the list to edit, review and send it, or create a new one." />}
      </SectionCard>

      <NewDraftDialog open={creating} onOpenChange={setCreating} onCreated={(d) => { list.reload(); open(d.id); }} />
    </div>
  );
}
