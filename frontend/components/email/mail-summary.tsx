"use client";

import { Quote, RefreshCw, Sparkles } from "lucide-react";
import { Notes, Spinner } from "@/components/finance/ui-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { MailError } from "@/components/email/mail-error";
import { formatDateTime } from "@/lib/email-format";
import { messageForEvidence } from "@/lib/email-quotes";
import type { Evidence, Message, ThreadSummary } from "@/types/email";

type Group = { title: string; items: Evidence[] };

/** AI summary panel. Every point shows the quote it came from; the link scrolls to and highlights the source message. */
export function MailSummary({ summary, messages, busy, error, onRun, onJump }: {
  summary: ThreadSummary | null; messages: Message[]; busy: boolean; error: unknown; onRun: (refresh: boolean) => void; onJump: (messageId: string) => void;
}) {
  return (
    <section aria-label="AI summary" className="space-y-4 rounded-2xl border bg-card p-5">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="flex items-center gap-2 font-semibold"><Sparkles className="size-4" aria-hidden />AI summary</h3>
        <div className="flex items-center gap-2" aria-live="polite">
          {busy && <Spinner label="Summarising with AI" />}
          {summary?.cached && <Badge variant="outline">Saved summary</Badge>}
          <Button type="button" size="sm" variant={summary ? "outline" : "default"} disabled={busy} onClick={() => onRun(!!summary)}>
            {summary ? <><RefreshCw />Refresh</> : <><Sparkles />Summarise this conversation</>}
          </Button>
        </div>
      </header>
      {!!error && <MailError error={error} onRetry={() => onRun(!!summary)} />}
      {!summary && !busy && !error && <p className="text-sm text-muted-foreground">Nothing is summarised until you ask. The summary quotes the real messages.</p>}
      {summary && <SummaryBody summary={summary} messages={messages} onJump={onJump} />}
    </section>
  );
}

function SummaryBody({ summary, messages, onJump }: { summary: ThreadSummary; messages: Message[]; onJump: (id: string) => void }) {
  const groups: Group[] = [
    { title: "Decisions", items: summary.decisions }, { title: "Questions", items: summary.questions }, { title: "Commitments", items: summary.commitments },
    { title: "Deadlines", items: summary.deadlines }, { title: "Waiting on you", items: summary.pending_responses },
  ];
  const important = summary.important_messages.filter((m) => typeof m.message_id === "string");
  return (
    <div className="space-y-4 text-sm">
      <div>
        <p className="font-medium">{summary.topic}</p>
        <p className="mt-1 whitespace-pre-wrap break-words">{summary.summary}</p>
      </div>
      <p className="text-xs text-muted-foreground">
        {summary.message_count} message{summary.message_count === 1 ? "" : "s"}
        {summary.first_date ? ` · ${formatDateTime(summary.first_date)}` : ""}{summary.last_date ? ` to ${formatDateTime(summary.last_date)}` : ""}
        {summary.truncated ? " · only the newest messages were used" : ""}
      </p>
      {summary.participants.length > 0 && (
        <div>
          <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Participants</h4>
          <ul className="mt-1 flex flex-wrap gap-2">
            {summary.participants.map((p) => (
              <li key={p.email}><Badge variant="outline">{p.is_you ? "You" : p.name || p.email} · {p.messages_sent} sent</Badge></li>
            ))}
          </ul>
        </div>
      )}
      {groups.map((g) => g.items.length > 0 && (
        <div key={g.title}>
          <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{g.title}</h4>
          <ul className="mt-1 space-y-2">
            {g.items.map((it, i) => <EvidenceRow key={`${g.title}-${i}`} item={it} messages={messages} onJump={onJump} />)}
          </ul>
        </div>
      ))}
      {important.length > 0 && (
        <div>
          <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Key messages</h4>
          <ul className="mt-1 space-y-1">
            {important.map((m, i) => {
              const id = String(m.message_id);
              const target = messages.some((x) => x.id === id) ? id : null;
              return (
                <li key={`${id}-${i}`} className="flex flex-wrap items-center gap-2">
                  <span className="whitespace-pre-wrap break-words">{String(m.reason ?? "")}</span>
                  {target && <Button type="button" variant="link" size="sm" className="h-auto p-0" onClick={() => onJump(target)}>Show message</Button>}
                </li>
              );
            })}
          </ul>
        </div>
      )}
      {summary.next_actions.length > 0 && (
        <div>
          <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Suggested next actions</h4>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">{summary.next_actions.map((a) => <li key={a} className="whitespace-pre-wrap break-words">{a}</li>)}</ul>
        </div>
      )}
      {summary.dropped_unsupported > 0 && (
        <p role="note" className="text-xs text-muted-foreground">
          {summary.dropped_unsupported} point{summary.dropped_unsupported === 1 ? " was" : "s were"} left out because the AI could not tie {summary.dropped_unsupported === 1 ? "it" : "them"} to a quote in the emails.
        </p>
      )}
      <Notes notes={[summary.note]} />
    </div>
  );
}

function EvidenceRow({ item, messages, onJump }: { item: Evidence; messages: Message[]; onJump: (id: string) => void }) {
  const target = messageForEvidence(item, messages);
  return (
    <li className="space-y-1 rounded-lg border p-2.5">
      <p className="whitespace-pre-wrap break-words">{item.text}</p>
      {(item.who || item.deadline_text) && (
        <p className="text-xs text-muted-foreground">{item.who ? `Who: ${item.who}` : ""}{item.who && item.deadline_text ? " · " : ""}{item.deadline_text ? `When: ${item.deadline_text}` : ""}</p>
      )}
      <blockquote className="flex gap-2 border-l-2 pl-2 text-xs italic text-muted-foreground">
        <Quote className="mt-0.5 size-3 shrink-0" aria-hidden /><span className="whitespace-pre-wrap break-words">{item.quote}</span>
      </blockquote>
      {target && <Button type="button" variant="link" size="sm" className="h-auto p-0 text-xs" onClick={() => onJump(target)}>Show in message</Button>}
    </li>
  );
}
