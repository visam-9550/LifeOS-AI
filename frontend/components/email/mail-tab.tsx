"use client";

import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Tags } from "lucide-react";
import { toast } from "sonner";
import { EmptyState, errorMessage, LoadingBlock, Notes, Spinner } from "@/components/finance/ui-states";
import { MailError } from "@/components/email/mail-error";
import { MailFilters } from "@/components/email/mail-filters";
import { MailImportant } from "@/components/email/mail-important";
import { MailList } from "@/components/email/mail-list";
import { MailThread } from "@/components/email/mail-thread";
import { Button } from "@/components/ui/button";
import { useAsync } from "@/hooks/use-async";
import { buildSearchQuery, EMPTY_FILTERS } from "@/lib/email-query";
import { cn } from "@/lib/utils";
import { classifyMessages, listAccounts, searchMail } from "@/services/email";
import type { Classified, MessageSummary, SearchFilters } from "@/types/email";

type View = "messages" | "important";
interface More { key: string; items: MessageSummary[]; token: string | null }

export function MailTab() {
  const router = useRouter();
  const params = useSearchParams();
  const [view, setView] = useState<View>("messages");
  const [applied, setApplied] = useState<SearchFilters>(EMPTY_FILTERS);
  const [picked, setPicked] = useState<string | null | undefined>(undefined);
  const threadId = picked !== undefined ? picked : params.get("thread");
  const accounts = useAsync((signal) => listAccounts(signal), []);

  function open(id: string) {
    setPicked(id);
    router.replace(`/email?tab=mail&thread=${encodeURIComponent(id)}`, { scroll: false });
  }
  function back() {
    setPicked(null);
    router.replace("/email?tab=mail", { scroll: false });
  }

  return (
    <div className="space-y-4">
      {threadId && <MailThread key={threadId} threadId={threadId} accountId={applied.account_id || undefined} onBack={back} />}
      <div className={cn("space-y-4", threadId && "hidden")}>
        <MailFilters accounts={accounts.data?.items ?? []} applied={applied} onApply={setApplied} />
        <div role="tablist" aria-label="Mail views" className="flex gap-1 border-b">
          {([["messages", "Messages"], ["important", "Important"]] as const).map(([id, label]) => (
            <button key={id} type="button" role="tab" aria-selected={view === id} onClick={() => setView(id)}
                    className={cn("-mb-px border-b-2 px-3 py-2 text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring", view === id ? "border-primary" : "border-transparent text-muted-foreground hover:text-foreground")}>
              {label}
            </button>
          ))}
        </div>
        {view === "messages" ? <Messages applied={applied} onOpen={(m) => open(m.thread_id)} /> : <MailImportant accountId={applied.account_id} onOpen={open} />}
      </div>
    </div>
  );
}

function Messages({ applied, onOpen }: { applied: SearchFilters; onOpen: (m: MessageSummary) => void }) {
  const [nonce, setNonce] = useState(0);
  const key = JSON.stringify([applied, nonce]);
  const first = useAsync((signal) => searchMail(buildSearchQuery(applied), signal), [key]);
  const [more, setMore] = useState<More | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState<unknown>(null);
  const [labels, setLabels] = useState<Record<string, Classified>>({});
  const [classifying, setClassifying] = useState(false);
  const [labelNote, setLabelNote] = useState<string | null>(null);

  const extra = more && more.key === key ? more : null;
  const items = [...(first.data?.items ?? []), ...(extra?.items ?? [])];
  const token = extra ? extra.token : first.data?.next_page_token ?? null;

  async function loadMore() {
    if (!token) return;
    setLoadingMore(true);
    setMoreError(null);
    try {
      const page = await searchMail(buildSearchQuery(applied, token));
      setMore({ key, items: [...(extra?.items ?? []), ...page.items], token: page.next_page_token });
    } catch (e) {
      setMoreError(e);
    } finally {
      setLoadingMore(false);
    }
  }

  async function classify() {
    setClassifying(true);
    try {
      const result = await classifyMessages(items.slice(0, 20).map((m) => m.id), applied.account_id || undefined);
      setLabels((prev) => ({ ...prev, ...Object.fromEntries(result.items.map((c) => [c.message_id, c])) }));
      setLabelNote(result.note);
      toast.success("Messages labelled.");
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setClassifying(false);
    }
  }

  if (first.loading) return <LoadingBlock label="Loading messages" lines={5} />;
  if (first.error) return <MailError error={first.error} onRetry={() => setNonce((n) => n + 1)} />;
  if (items.length === 0) return <EmptyState title="No messages found" hint="Nothing matched. Try different words or fewer filters." />;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p role="status" className="text-xs text-muted-foreground">
          Showing {items.length} message{items.length === 1 ? "" : "s"}{first.data?.estimated_total ? ` of about ${first.data.estimated_total}` : ""}.
        </p>
        <div className="flex items-center gap-2" aria-live="polite">
          {classifying && <Spinner label="Labelling with AI" />}
          <Button type="button" size="sm" variant="outline" disabled={classifying} onClick={classify}><Tags />Label the first {Math.min(items.length, 20)}</Button>
        </div>
      </div>
      <MailList items={items} labels={labels} onOpen={onOpen} />
      {moreError ? <MailError error={moreError} /> : null}
      {token && (
        <div className="flex justify-center">
          <Button type="button" variant="outline" disabled={loadingMore} onClick={loadMore}>{loadingMore ? <Spinner label="Loading more" /> : "Load more"}</Button>
        </div>
      )}
      {labelNote && <Notes notes={[labelNote]} />}
    </div>
  );
}
