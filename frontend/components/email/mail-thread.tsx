"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, ListChecks, RefreshCw, Reply, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { LoadingBlock, Notes, Spinner, errorMessage } from "@/components/finance/ui-states";
import { useMailActivity } from "@/components/email/mail-activity";
import { MailAiReply } from "@/components/email/mail-ai-reply";
import { MailError } from "@/components/email/mail-error";
import { MailMessage } from "@/components/email/mail-message";
import { MailSummary } from "@/components/email/mail-summary";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useAsync } from "@/hooks/use-async";
import { messageDomId } from "@/lib/email-quotes";
import { extractActions, getThread, summarizeThread } from "@/services/email";
import { createDraft } from "@/services/email-drafts";
import type { ActionList, ThreadSummary } from "@/types/email";

/** A conversation the way Gmail shows it: toolbar, large subject, the latest and unread messages open, older ones one line each, reply bar at the bottom. */
export function MailThread({ threadId, accountId, onBack }: { threadId: string; accountId?: string; onBack: () => void }) {
  const router = useRouter();
  const { data: thread, error, loading, reload } = useAsync((signal) => getThread(threadId, accountId, signal), [threadId, accountId]);
  const [summary, setSummary] = useState<{ id: string; value: ThreadSummary } | null>(null);
  const [summaryBusy, setSummaryBusy] = useState(false);
  const [summaryError, setSummaryError] = useState<unknown>(null);
  const { noteActionsFound } = useMailActivity();
  // Action items are found automatically when a conversation opens; an email already checked is never sent to the model again.
  const auto = useAsync(() => extractActions(threadId, accountId, true).then((r) => { if (r.new) noteActionsFound(); return r; }), [threadId, accountId]);
  const [found, setFound] = useState<{ id: string; value: ActionList } | null>(null);
  const [finding, setFinding] = useState(false);
  const [aiOpen, setAiOpen] = useState(false);
  const [plainBusy, setPlainBusy] = useState(false);
  const [toggled, setToggled] = useState<Record<string, boolean>>({});
  const [jumpTo, setJumpTo] = useState<{ id: string; n: number } | null>(null);
  const [highlight, setHighlight] = useState<string | null>(null);

  const messages = thread?.messages ?? [];
  const lastId = messages[messages.length - 1]?.id;
  const isOpen = (id: string, unread: boolean) => toggled[id] ?? (id === lastId || unread || messages.length === 1);

  useEffect(() => {
    if (!jumpTo) return;
    document.getElementById(messageDomId(jumpTo.id))?.scrollIntoView({ behavior: "smooth", block: "center" });
    const t = setTimeout(() => setHighlight(null), 3000);
    return () => clearTimeout(t);
  }, [jumpTo]);

  async function runSummary(refresh: boolean) {
    setSummaryBusy(true);
    setSummaryError(null);
    try {
      const value = await summarizeThread(threadId, { accountId, refresh });
      setSummary({ id: threadId, value });
      toast.success(value.cached ? "Showing the saved summary." : "Summary ready.");
    } catch (e) {
      setSummaryError(e);
    } finally {
      setSummaryBusy(false);
    }
  }

  async function checkAgain() {
    setFinding(true);
    try {
      const result = await extractActions(threadId, accountId);
      setFound({ id: threadId, value: result });
      if (result.new) noteActionsFound();
      toast.success(result.new ? `${result.new} new action item${result.new === 1 ? "" : "s"} found.` : "No new action items found.");
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setFinding(false);
    }
  }

  async function writeMyself() {
    setPlainBusy(true);
    try {
      const draft = await createDraft({ thread_id: threadId, account_id: accountId ?? null });
      router.push(`/email?tab=drafts&draft=${encodeURIComponent(draft.id)}`);
    } catch (e) {
      toast.error(errorMessage(e));
      setPlainBusy(false);
    }
  }

  function jump(messageId: string) {
    setToggled((t) => ({ ...t, [messageId]: true }));
    setHighlight(messageId);
    setJumpTo((j) => ({ id: messageId, n: (j?.n ?? 0) + 1 }));
  }

  const shownSummary = summary && summary.id === threadId ? summary.value : null;
  const subject = messages.find((m) => m.subject)?.subject || "(no subject)";

  return (
    <div className="flex min-w-0 flex-col">
      <div className="flex flex-wrap items-center gap-1.5 border-b px-3 py-2">
        <Button type="button" variant="ghost" size="icon" aria-label="Back to messages" title="Back to messages" onClick={onBack}><ArrowLeft /></Button>
        <div className="flex-1" />
        <Button type="button" size="sm" variant="outline" disabled={!thread} onClick={() => setAiOpen(true)}><Sparkles />Reply with AI</Button>
      </div>

      {loading && !thread ? <div className="p-4"><LoadingBlock label="Loading conversation" lines={4} /></div>
        : error && !thread ? <div className="p-4"><MailError error={error} onRetry={reload} /></div>
        : thread && (
          <>
            <header className="flex flex-wrap items-center gap-3 px-4 pb-3 pt-5 sm:px-6">
              <h2 className="min-w-0 break-words text-xl font-normal leading-snug sm:text-[1.375rem]">{subject}</h2>
              <Badge variant="secondary" className="rounded-md">Inbox</Badge>
            </header>
            {thread.truncated && <p role="note" className="px-4 pb-2 text-xs text-muted-foreground sm:px-6">{thread.note}</p>}
            <div className="space-y-4 px-2 pb-4 sm:px-4">
              <MailSummary summary={shownSummary} messages={messages} busy={summaryBusy} error={summaryError} onRun={runSummary} onJump={jump} />
              <FoundActions result={found && found.id === threadId ? found.value : auto.data} checking={auto.loading && !auto.data} rechecking={finding}
                            failed={!!auto.error && !auto.data} onCheckAgain={checkAgain} />
              <ol className="overflow-hidden rounded-2xl border bg-card" aria-label="Messages in this conversation, oldest first">
                {messages.map((m) => (
                  <MailMessage key={m.id} message={m} accountEmail={thread.account} accountId={accountId} highlighted={highlight === m.id}
                               expanded={isOpen(m.id, m.unread)} canCollapse={messages.length > 1} onToggle={() => setToggled((t) => ({ ...t, [m.id]: !isOpen(m.id, m.unread) }))} />
                ))}
              </ol>

              {aiOpen ? <MailAiReply threadId={threadId} accountId={accountId} onClose={() => setAiOpen(false)} /> : (
                <div className="flex flex-wrap gap-2 px-1" role="group" aria-label="Reply options">
                  <Button type="button" variant="outline" className="rounded-full px-5" onClick={() => setAiOpen(true)}><Sparkles />Reply with AI</Button>
                  <Button type="button" variant="outline" className="rounded-full px-5" disabled={plainBusy} onClick={writeMyself}>{plainBusy ? <Spinner label="Opening a draft" /> : <><Reply />Reply</>}</Button>
                </div>
              )}
              <Notes notes={["Mail is shown as plain text. Images in it are never loaded, and a link only opens when you click it."]} />
            </div>
          </>
        )}
    </div>
  );
}

/** Action items in this conversation, found automatically when it opens. Quiet when there are none; "Check again" asks the model once more. */
function FoundActions({ result, checking, rechecking, failed, onCheckAgain }: {
  result: ActionList | null; checking: boolean; rechecking: boolean; failed: boolean; onCheckAgain: () => void;
}) {
  const again = (
    <button type="button" onClick={onCheckAgain} disabled={rechecking} className="inline-flex items-center gap-1 text-xs text-muted-foreground underline-offset-2 outline-none hover:text-foreground hover:underline focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50">
      {rechecking ? <Spinner label="Checking again" /> : <><RefreshCw className="size-3" aria-hidden />Check again</>}
    </button>
  );
  if (checking) return <p className="flex items-center gap-2 px-2 text-xs text-muted-foreground" aria-live="polite"><Spinner label="Checking this conversation for action items" /></p>;
  if (failed && !result) return <p className="flex items-center gap-3 px-2 text-xs text-muted-foreground">Action items could not be checked right now. {again}</p>;
  if (!result) return null;
  if (result.items.length === 0) {
    return <p className="flex flex-wrap items-center gap-3 px-2 text-xs text-muted-foreground" aria-live="polite"><ListChecks className="size-3.5" aria-hidden />No action items in this conversation. {again}</p>;
  }
  return (
    <section aria-label="Action items found" className="space-y-2 rounded-2xl border bg-card p-4 text-sm" aria-live="polite">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 font-semibold"><ListChecks className="size-4 text-gold-ink" aria-hidden />Action items in this conversation</h3>
        {again}
      </div>
      <ul className="space-y-2">
        {result.items.map((a) => (
          <li key={a.id} className="space-y-1 rounded-lg border p-2.5">
            <p className="flex flex-wrap items-center gap-2"><Badge variant="outline" className="capitalize">{a.kind}</Badge><span className="whitespace-pre-wrap break-words">{a.text}</span>
              {a.status !== "open" && <Badge variant="secondary" className="capitalize">{a.status}</Badge>}</p>
            <p className="whitespace-pre-wrap break-words text-xs italic text-muted-foreground">&ldquo;{a.quote}&rdquo;</p>
          </li>
        ))}
      </ul>
      {result.dropped_unsupported > 0 && <p className="text-xs text-muted-foreground">{result.dropped_unsupported} suggestion(s) were left out because they could not be tied to a quote.</p>}
      <p className="text-xs text-muted-foreground">Found automatically. Nothing becomes a task or reminder unless you ask. <Link href="/email?tab=actions" className="font-medium underline">Open Action items</Link> to convert or dismiss them.</p>
    </section>
  );
}
