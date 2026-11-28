"use client";

import { useState } from "react";
import { AlertTriangle, ChevronDown, ChevronUp, Paperclip, Star } from "lucide-react";
import { MailAttachment } from "@/components/email/mail-attachment";
import { MailAvatar } from "@/components/email/mail-avatar";
import { MailBody } from "@/components/email/mail-body";
import { fullDate, listDate, preview, senderName } from "@/lib/email-body";
import { messageDomId } from "@/lib/email-quotes";
import { cn } from "@/lib/utils";
import type { Address, Message } from "@/types/email";

const label = (a: Address, me: string) => (a.email.toLowerCase() === me ? "me" : senderName(a));
const full = (a: Address) => (a.name ? `${a.name} <${a.email}>` : a.email);

/**
 * One message of a conversation, like Gmail: collapsed it is a single line (avatar, name, preview, date); expanded it shows the header with
 * "to me" details, the body (quoted history folded), warnings and attachments. Everything from the mail is shown as plain text.
 */
export function MailMessage({ message: m, accountEmail, accountId, expanded, onToggle, highlighted, canCollapse }: {
  message: Message; accountEmail: string; accountId?: string; expanded: boolean; onToggle: () => void; highlighted: boolean; canCollapse: boolean;
}) {
  const [details, setDetails] = useState(false);
  const me = accountEmail.toLowerCase();
  const name = senderName(m.sender);
  const recipients = m.to.length ? m.to.map((a) => label(a, me)).join(", ") : "(nobody listed)";

  return (
    <li id={messageDomId(m.id)} aria-current={highlighted ? "true" : undefined}
        className={cn("border-b last:border-b-0 transition-colors", highlighted && "bg-accent/40 ring-2 ring-inset ring-ring")}>
      {!expanded ? (
        <button type="button" onClick={onToggle} aria-expanded={false} aria-label={`Show message from ${name}`}
                className="flex w-full items-center gap-3 px-4 py-3 text-left outline-none hover:bg-accent/40 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring">
          <MailAvatar address={m.sender} />
          <span className="w-28 shrink-0 truncate text-sm font-medium sm:w-44">{name}</span>
          <span className="min-w-0 flex-1 truncate text-sm text-muted-foreground">{preview(m.body_text)}</span>
          {m.has_attachments && <Paperclip className="size-3.5 shrink-0 text-muted-foreground" aria-hidden />}
          <span className="shrink-0 text-xs text-muted-foreground">{listDate(m.date)}</span>
        </button>
      ) : (
        <div className="px-4 py-4">
          <div className="flex items-start gap-3">
            <MailAvatar address={m.sender} />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                <p className="min-w-0 break-words text-sm"><span className="font-semibold">{name}</span> {m.sender && <span className="break-all text-xs text-muted-foreground">&lt;{m.sender.email}&gt;</span>}</p>
                <span className="flex items-center gap-2 text-xs text-muted-foreground">
                  {m.starred && <Star className="size-4 fill-amber-400 text-amber-400" aria-label="Starred" />}
                  {fullDate(m.date)}
                </span>
              </div>
              <button type="button" aria-expanded={details} onClick={() => setDetails((d) => !d)}
                      className="inline-flex max-w-full items-center gap-0.5 text-xs text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring">
                <span className="truncate">to {recipients}</span><ChevronDown className={cn("size-3.5 shrink-0 transition-transform", details && "rotate-180")} aria-hidden />
              </button>
              {details && (
                <dl className="mt-2 grid grid-cols-[3.5rem_1fr] gap-x-2 gap-y-0.5 rounded-lg border bg-muted/30 p-3 text-xs">
                  <dt className="text-muted-foreground">from:</dt><dd className="break-all">{m.sender ? full(m.sender) : "Unknown sender"}</dd>
                  <dt className="text-muted-foreground">to:</dt><dd className="break-all">{m.to.length ? m.to.map(full).join(", ") : "(nobody listed)"}</dd>
                  {m.cc.length > 0 && <><dt className="text-muted-foreground">cc:</dt><dd className="break-all">{m.cc.map(full).join(", ")}</dd></>}
                  <dt className="text-muted-foreground">date:</dt><dd>{fullDate(m.date)}</dd>
                  <dt className="text-muted-foreground">subject:</dt><dd className="break-words">{m.subject || "(no subject)"}</dd>
                </dl>
              )}
            </div>
            {canCollapse && (
              <button type="button" onClick={onToggle} aria-expanded aria-label={`Hide message from ${name}`}
                      className="rounded-full p-1 text-muted-foreground outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"><ChevronUp className="size-4" /></button>
            )}
          </div>

          <div className="mt-4 space-y-3 sm:pl-[3.25rem]">
            {m.signals.length > 0 && (
              <ul className="space-y-1" aria-label="Possible risks in this message">
                {m.signals.map((s) => (
                  <li key={s.code} className="flex gap-2 rounded-lg bg-destructive/10 p-2 text-xs text-destructive"><AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden />Warning: {s.label}</li>
                ))}
              </ul>
            )}
            <MailBody text={m.body_text} />
            {m.body_truncated && <p className="text-xs text-muted-foreground">This message is long: only the beginning is shown.</p>}
            {m.attachments.length > 0 && (
              <div className="space-y-2 border-t pt-3">
                <h4 className="text-xs font-semibold text-muted-foreground">{m.attachments.length} attachment{m.attachments.length === 1 ? "" : "s"}</h4>
                <ul className="grid gap-2 sm:grid-cols-2">{m.attachments.map((a) => <MailAttachment key={a.id} attachment={a} accountId={accountId} />)}</ul>
              </div>
            )}
          </div>
        </div>
      )}
    </li>
  );
}
