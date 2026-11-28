"use client";

import { useMemo, useState } from "react";
import { cleanBody, shortUrl, splitBody, tokenize } from "@/lib/email-body";

/** Paragraphs of plain text with http(s) addresses as links. Mail text is never rendered as HTML. */
function Prose({ text }: { text: string }) {
  return (
    <>
      {text.split(/\n{2,}/).map((para, i) => (
        <p key={i} className="whitespace-pre-wrap break-words [overflow-wrap:anywhere]">
          {tokenize(para).map((t, j) =>
            t.kind === "link" ? (
              <a key={j} href={t.href} target="_blank" rel="noopener noreferrer nofollow" title={t.href} className="text-gold-ink underline-offset-2 hover:underline">{shortUrl(t.text)}</a>
            ) : <span key={j}>{t.text}</span>)}
        </p>
      ))}
    </>
  );
}

/** A message body the way a mail client shows it: the message itself, links you can open, and the quoted history folded behind a "⋯" button. */
export function MailBody({ text }: { text: string }) {
  const blocks = useMemo(() => splitBody(cleanBody(text)), [text]);
  const [open, setOpen] = useState<Record<number, boolean>>({});
  if (blocks.length === 0) return <p className="text-sm text-muted-foreground">(no text content)</p>;
  const onlyQuote = blocks.every((b) => b.kind === "quote");
  return (
    <div className="space-y-3 text-sm leading-relaxed text-foreground">
      {blocks.map((b, i) => {
        if (b.kind === "text") return <div key={i} className="space-y-3"><Prose text={b.text} /></div>;
        const shown = onlyQuote || open[i];
        return (
          <div key={i} className="space-y-2">
            {!onlyQuote && (
              <button type="button" aria-expanded={!!open[i]} aria-label={open[i] ? "Hide quoted text" : "Show quoted text"} onClick={() => setOpen((o) => ({ ...o, [i]: !o[i] }))}
                      className="inline-flex h-4 items-center rounded-full bg-muted px-2 text-xs leading-none tracking-widest text-muted-foreground outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">
                ⋯
              </button>
            )}
            {shown && <div className="space-y-3 border-l-2 pl-3 text-muted-foreground"><Prose text={b.text} /></div>}
          </div>
        );
      })}
    </div>
  );
}
