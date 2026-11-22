"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowLeft, ListChecks, Reply } from "lucide-react";
import { toast } from "sonner";
import { LoadingBlock, Notes, Spinner, errorMessage } from "@/components/finance/ui-states";
import { MailAttachment } from "@/components/email/mail-attachment";
import { MailError } from "@/components/email/mail-error";
import { MailReplyDialogContent } from "@/components/email/mail-reply-dialog";
import { MailSummary } from "@/components/email/mail-summary";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { useAsync } from "@/hooks/use-async";
import { formatAddress, formatDateTime } from "@/lib/email-format";
import { messageDomId } from "@/lib/email-quotes";
import { cn } from "@/lib/utils";
import { extractActions, getThread, summarizeThread } from "@/services/email";
import type { ActionList, Message, ThreadSummary } from "@/types/email";

export function MailThread({ threadId, accountId, onBack }: { threadId: string; accountId?: string; onBack: () => void }) {
  const { data: thread, error, loading, reload } = useAsync((signal) => getThread(threadId, accountId, signal), [threadId, accountId]);
  const [summary, setSummary] = useState<{ id: string; value: ThreadSummary } | null>(null);
  const [summaryBusy, setSummaryBusy] = useState(false);
  const [summaryError, setSummaryError] = useState<unknown>(null);
  const [found, setFound] = useState<ActionList | null>(null);
  const [finding, setFinding] = useState(false);
  const [replyOpen, setReplyOpen] = useState(false);
  const [highlight, setHighlight] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);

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

  async function findActions() {
    setFinding(true);
    try {
      const result = await extractActions(threadId, accountId);
      setFound(result);
      toast.success(result.new ? `${result.new} new action item${result.new === 1 ? "" : "s"} found.` : "No new action items found.");
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setFinding(false);
    }
  }

  function jump(messageId: string) {
    document.getElementById(messageDomId(messageId))?.scrollIntoView({ behavior: "smooth", block: "center" });
    setHighlight(messageId);
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setHighlight(null), 3000);
  }

  const messages = thread?.messages ?? [];
  const shownSummary = summary && summary.id === threadId ? summary.value : null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" variant="ghost" size="sm" onClick={onBack}><ArrowLeft />Back to messages</Button>
        <div className="flex-1" />
        <Button type="button" size="sm" variant="outline" disabled={finding || !thread} onClick={findActions}>
          {finding ? <Spinner label="Looking for action items" /> : <><ListChecks />Find action items</>}
        </Button>
        <Button type="button" size="sm" disabled={!thread} onClick={() => setReplyOpen(true)}><Reply />Reply with AI</Button>
      </div>

      {loading && !thread ? <LoadingBlock label="Loading conversation" lines={3} />
        : error && !thread ? <MailError error={error} onRetry={reload} />
        : thread && (
          <>
            {thread.truncated && <p role="note" className="text-xs text-muted-foreground">{thread.note}</p>}
            <MailSummary summary={shownSummary} messages={messages} busy={summaryBusy} error={summaryError} onRun={runSummary} onJump={jump} />
            {found && <FoundActions result={found} />}
            <ol className="space-y-3" aria-label="Messages in this conversation, oldest first">
              {messages.map((m) => <MessageCard key={m.id} message={m} accountId={accountId} highlighted={highlight === m.id} />)}
            </ol>
            <Notes notes={["Mail text is shown exactly as received, as plain text. Links and images in it are not opened or loaded."]} />
          </>
        )}

      <Dialog open={replyOpen} onOpenChange={setReplyOpen}>
        {replyOpen && <MailReplyDialogContent threadId={threadId} accountId={accountId} />}
      </Dialog>
    </div>
  );
}

function FoundActions({ result }: { result: ActionList }) {
  return (
    <section aria-label="Action items found" className="space-y-2 rounded-2xl border bg-card p-4 text-sm" aria-live="polite">
      <h3 className="font-semibold">Action items in this conversation</h3>
      {result.items.length === 0 ? <p className="text-muted-foreground">No action items were found.</p> : (
        <ul className="space-y-2">
          {result.items.map((a) => (
            <li key={a.id} className="space-y-1 rounded-lg border p-2.5">
              <p className="flex flex-wrap items-center gap-2"><Badge variant="outline" className="capitalize">{a.kind}</Badge><span className="whitespace-pre-wrap break-words">{a.text}</span></p>
              <p className="whitespace-pre-wrap break-words text-xs italic text-muted-foreground">&ldquo;{a.quote}&rdquo;</p>
            </li>
          ))}
        </ul>
      )}
      {result.dropped_unsupported > 0 && <p className="text-xs text-muted-foreground">{result.dropped_unsupported} suggestion(s) were left out because they could not be tied to a quote.</p>}
      <p className="text-xs text-muted-foreground">{result.note} <Link href="/email?tab=actions" className="font-medium underline">Open Action items</Link> to convert or dismiss them.</p>
    </section>
  );
}

function MessageCard({ message: m, accountId, highlighted }: { message: Message; accountId?: string; highlighted: boolean }) {
  return (
    <li id={messageDomId(m.id)} className={cn("space-y-3 rounded-2xl border bg-card p-4 transition-shadow", highlighted && "ring-2 ring-ring")} aria-current={highlighted ? "true" : undefined}>
      <header className="space-y-0.5 text-sm">
        <p className="flex flex-wrap items-baseline justify-between gap-2">
          <span className="font-medium break-all">{formatAddress(m.sender)}</span>
          <span className="text-xs text-muted-foreground">{formatDateTime(m.date)}</span>
        </p>
        <p className="break-all text-xs text-muted-foreground">To: {m.to.length ? m.to.map(formatAddress).join(", ") : "(nobody listed)"}</p>
        {m.cc.length > 0 && <p className="break-all text-xs text-muted-foreground">Cc: {m.cc.map(formatAddress).join(", ")}</p>}
        <p className="pt-1 font-medium">{m.subject || "(no subject)"}</p>
      </header>
      {m.signals.length > 0 && (
        <ul className="space-y-1" aria-label="Possible risks in this message">
          {m.signals.map((s) => (
            <li key={s.code} className="flex gap-2 rounded bg-destructive/10 p-2 text-xs text-destructive"><AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden />Warning: {s.label}</li>
          ))}
        </ul>
      )}
      <div className="whitespace-pre-wrap break-words text-sm">{m.body_text || "(no text content)"}</div>
      {m.body_truncated && <p className="text-xs text-muted-foreground">This message is long: only the beginning is shown.</p>}
      {m.attachments.length > 0 && (
        <div className="space-y-2">
          <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Attachments ({m.attachments.length})</h4>
          <ul className="space-y-2">{m.attachments.map((a) => <MailAttachment key={a.id} attachment={a} accountId={accountId} />)}</ul>
        </div>
      )}
    </li>
  );
}
