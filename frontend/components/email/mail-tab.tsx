"use client";

import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { RefreshCw, Tags } from "lucide-react";
import { toast } from "sonner";
import { EmptyState, errorMessage, LoadingBlock, Notes, Spinner } from "@/components/finance/ui-states";
import { MailError } from "@/components/email/mail-error";
import { MailFilters } from "@/components/email/mail-filters";
import { MailList } from "@/components/email/mail-list";
import { MailPriority } from "@/components/email/mail-priority";
import { activeNav, MailNav, presetFor, type MailNavKey } from "@/components/email/mail-nav";
import { MailThread } from "@/components/email/mail-thread";
import { Button } from "@/components/ui/button";
import { useAsync } from "@/hooks/use-async";
import { buildSearchQuery, EMPTY_FILTERS } from "@/lib/email-query";
import { cn } from "@/lib/utils";
import { classifyMessages, listAccounts, searchMail } from "@/services/email";
import type { Classified, MessageSummary, SearchFilters } from "@/types/email";

interface More { key: string; items: MessageSummary[]; token: string | null }

/** The Mail tab laid out like Gmail: search bar on top, folders on the left, the message list (or the open conversation) in the middle. */
export function MailTab() {
  const router = useRouter();
  const params = useSearchParams();
  const [important, setImportant] = useState(false);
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
  function pick(key: MailNavKey) {
    if (threadId) back();
    if (key === "important") { setImportant(true); return; }
    setImportant(false);
    setApplied(presetFor(key, applied.account_id));
  }
  function search(f: SearchFilters) {
    if (threadId) back();
    setImportant(false);
    setApplied(f);
  }

  return (
    <div className="space-y-3">
      <MailFilters accounts={accounts.data?.items ?? []} applied={applied} onApply={search} />
      <div className="flex min-h-[32rem] flex-col overflow-hidden rounded-2xl border bg-card md:flex-row">
        <MailNav active={activeNav(applied, important)} onPick={pick} />
        <div className="min-w-0 flex-1">
          {threadId && <MailThread key={threadId} threadId={threadId} accountId={applied.account_id || undefined} onBack={back} />}
          <div className={cn(threadId && "hidden")}>
            {important ? <div className="p-4"><MailPriority accountId={applied.account_id} onOpen={open} /></div> : <Messages applied={applied} onOpen={(m) => open(m.thread_id)} />}
          </div>
        </div>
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

  if (first.loading) return <div className="p-4"><LoadingBlock label="Loading messages" lines={5} /></div>;
  if (first.error) return <div className="p-4"><MailError error={first.error} onRetry={() => setNonce((n) => n + 1)} /></div>;
  if (items.length === 0) return <div className="p-4"><EmptyState title="No messages found" hint="Nothing matched. Try different words or fewer filters." /></div>;

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-2">
        <div className="flex items-center gap-1">
          <Button type="button" variant="ghost" size="icon-sm" aria-label="Refresh" title="Refresh" onClick={() => setNonce((n) => n + 1)}><RefreshCw /></Button>
          <p role="status" className="text-xs text-muted-foreground">
            Showing {items.length} message{items.length === 1 ? "" : "s"}{first.data?.estimated_total ? ` of about ${first.data.estimated_total}` : ""}.
          </p>
        </div>
        <div className="flex items-center gap-2" aria-live="polite">
          {classifying && <Spinner label="Labelling with AI" />}
          <Button type="button" size="sm" variant="ghost" disabled={classifying} onClick={classify}><Tags />Label the first {Math.min(items.length, 20)}</Button>
        </div>
      </div>
      <MailList items={items} labels={labels} onOpen={onOpen} />
      {moreError ? <div className="p-4"><MailError error={moreError} /></div> : null}
      {token && (
        <div className="flex justify-center border-t p-3">
          <Button type="button" variant="outline" disabled={loadingMore} onClick={loadMore}>{loadingMore ? <Spinner label="Loading more" /> : "Load more"}</Button>
        </div>
      )}
      {labelNote && <div className="p-3"><Notes notes={[labelNote]} /></div>}
    </div>
  );
}
