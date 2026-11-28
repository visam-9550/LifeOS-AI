"use client";

import { useState } from "react";
import { Check, X } from "lucide-react";
import { ToolbarSelect } from "@/components/finance/fields";
import { EmptyState, ErrorState, LoadingBlock, Notes, SectionCard } from "@/components/finance/ui-states";
import { useAsync } from "@/hooks/use-async";
import { formatWhen } from "@/lib/email-drafts-helpers";
import { humanize } from "@/lib/email-drafts-insights";
import { getHistory } from "@/services/email-drafts";

/** The operations log. It records what was done and how it ended, never message content. */
export function ExecutionHistory() {
  const [action, setAction] = useState("");
  const data = useAsync((signal) => getHistory(undefined, 100, signal), []);
  const items = data.data?.items ?? [];
  const actions = [...new Set(items.map((i) => i.action))].sort();
  const shown = action ? items.filter((i) => i.action === action) : items;

  return (
    <SectionCard title="Execution history" description="What was done with your mail and how it ended."
                 actions={actions.length > 0 ? <ToolbarSelect label="Filter by action" value={action} onChange={(e) => setAction(e.target.value)} options={[{ value: "", label: "All actions" }, ...actions.map((a) => ({ value: a, label: humanize(a) }))]} /> : undefined}>
      <div aria-live="polite">
        {data.loading && !data.data ? <LoadingBlock label="Loading history" /> : data.error && !data.data ? <ErrorState error={data.error} onRetry={data.reload} /> : null}
      </div>
      {data.data && (
        <>
          {shown.length === 0 ? <EmptyState title="No operations recorded" hint={action ? "Nothing matches this action." : "Operations appear here as you use your mail."} /> : (
            <div className="overflow-x-auto rounded-xl border bg-card shadow-xs">
              <table className="w-full text-sm">
                <caption className="sr-only">Mail operations, newest first</caption>
                <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
                  <tr>
                    <th scope="col" className="px-3 py-2">When</th><th scope="col" className="px-3 py-2">Action</th><th scope="col" className="px-3 py-2">Result</th>
                    <th scope="col" className="px-3 py-2 text-right">Time taken</th><th scope="col" className="px-3 py-2">Related</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {shown.map((i) => {
                    const ok = i.status === "ok";
                    const related = [i.draft_id && `draft ${i.draft_id}`, i.thread_id && `conversation ${i.thread_id}`, i.message_id && `message ${i.message_id}`, i.execution_id && `execution ${i.execution_id}`].filter(Boolean);
                    return (
                      <tr key={i.id}>
                        <td className="whitespace-nowrap px-3 py-2 text-muted-foreground">{formatWhen(i.created_at)}</td>
                        <th scope="row" className="px-3 py-2 text-left font-medium">{humanize(i.action)}</th>
                        <td className="px-3 py-2">
                          {ok ? <span className="inline-flex items-center gap-1 text-green-800 dark:text-green-300"><Check className="size-3.5" aria-hidden />OK</span>
                              : <span className="inline-flex items-center gap-1 font-medium text-destructive"><X className="size-3.5" aria-hidden />Failed{i.error_category ? `: ${humanize(i.error_category)}` : ""}</span>}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">{i.latency_ms} ms</td>
                        <td className="max-w-64 break-all px-3 py-2 text-xs text-muted-foreground">{related.join(" · ") || "-"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          <Notes notes={[data.data.note || "Operations only: what was done and how it ended. Message content is never stored here."]} />
        </>
      )}
    </SectionCard>
  );
}
