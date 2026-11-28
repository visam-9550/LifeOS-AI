"use client";

import { Fragment, useRef, useState } from "react";
import { BookOpen, Lightbulb } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { citationSet, modeLabel, splitFences, splitMarkers } from "@/lib/learning-mentor-text";
import type { Citation, TutorMode } from "@/types/learning-mentor";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  mode?: TutorMode;
  hintNumber?: number;
  citations?: Citation[];
  /** Only for the live reply of this session (not stored by the server). */
  meta?: { note: string; requestedDocuments: boolean; usedDocuments: boolean; excludedSuspicious: number };
}

/** Prose with `[n]` buttons for citations that exist; unknown markers stay plain text. Never HTML. */
function Prose({ text, valid, onCite }: { text: string; valid: Set<number>; onCite: (n: number) => void }) {
  return (
    <p className="whitespace-pre-wrap break-words">
      {splitMarkers(text, valid).map((p, i) => p.type === "cite"
        ? <button key={i} type="button" onClick={() => onCite(p.n)} aria-label={`Citation ${p.n}`} className="mx-0.5 rounded px-1 align-baseline text-xs font-semibold text-gold-ink underline-offset-2 hover:underline focus-visible:ring-2 focus-visible:ring-ring">{p.label}</button>
        : <Fragment key={i}>{p.text}</Fragment>)}
    </p>
  );
}

export function TutorMessageView({ message }: { message: ChatMessage }) {
  const [open, setOpen] = useState<number | null>(null);
  const cards = useRef<Record<number, HTMLLIElement | null>>({});
  const citations = message.citations ?? [];
  const valid = citationSet(citations);

  function onCite(n: number) {
    setOpen(n);
    requestAnimationFrame(() => cards.current[n]?.scrollIntoView?.({ block: "nearest", behavior: "smooth" }));
  }

  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-sm text-primary-foreground"><p className="whitespace-pre-wrap break-words">{message.content}</p></div>
      </div>
    );
  }

  const meta = message.meta;
  return (
    <div className="flex">
      <div className="w-full max-w-[92%] space-y-2 rounded-2xl rounded-bl-sm border bg-card px-4 py-3 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-semibold">Tutor</span>
          {message.mode && message.mode !== "explain" && <Badge variant="accent"><Lightbulb className="size-3" aria-hidden />{modeLabel(message.mode, message.hintNumber)}</Badge>}
          {message.mode === "explain" && <Badge variant="outline">{modeLabel("explain")}</Badge>}
        </div>
        <div className="space-y-2">
          {splitFences(message.content).map((b, i) => b.type === "code"
            ? <pre key={i} className="overflow-x-auto rounded-lg bg-muted p-3 text-xs"><code aria-label={b.lang ? `${b.lang} code` : "code"}>{b.code}</code></pre>
            : <Prose key={i} text={b.text} valid={valid} onCite={onCite} />)}
        </div>
        {citations.length > 0 && (
          <ul className="space-y-1.5" aria-label="Sources from your documents">
            {citations.map((c) => (
              <li key={c.n} ref={(el) => { cards.current[c.n] = el; }} id={`cite-${message.id}-${c.n}`} className="rounded-lg border bg-muted/40 p-2 text-xs">
                <button type="button" aria-expanded={open === c.n} onClick={() => setOpen(open === c.n ? null : c.n)} className="flex w-full items-center gap-2 text-left font-medium">
                  <BookOpen className="size-3.5 shrink-0" aria-hidden /><span>[{c.n}] {c.title}{c.section ? ` > ${c.section}` : ""}</span>
                </button>
                {open === c.n && <p className="mt-1.5 whitespace-pre-wrap break-words text-muted-foreground">{c.snippet || "No excerpt available."}</p>}
              </li>
            ))}
          </ul>
        )}
        {meta && (
          <div className="space-y-1 text-xs text-muted-foreground">
            {meta.requestedDocuments && !meta.usedDocuments && <p>No document was used for this answer: nothing relevant was found in your documents.</p>}
            {meta.excludedSuspicious > 0 && <p>{meta.excludedSuspicious} passage(s) that look like instructions were excluded from the answer.</p>}
            <p>{meta.note}</p>
          </div>
        )}
      </div>
    </div>
  );
}
