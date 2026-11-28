"use client";

import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import type { ReplyLength, ReplyTone } from "@/types/email";

/** The shared Textarea is borderless (it is the chat composer); text areas inside forms need a visible box. */
export const BOXED = "resize-y rounded-lg border border-input px-3 py-2 shadow-xs transition-[color,box-shadow] focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50";

export const TONES: { value: ReplyTone; label: string }[] = [
  { value: "professional", label: "Professional" }, { value: "formal", label: "Formal" }, { value: "friendly", label: "Friendly" }, { value: "polite", label: "Polite" },
  { value: "casual", label: "Casual" }, { value: "persuasive", label: "Persuasive" }, { value: "apologetic", label: "Apologetic" }, { value: "concise", label: "Concise" },
];
export const LENGTHS: { value: ReplyLength; label: string }[] = [{ value: "short", label: "Short" }, { value: "medium", label: "Medium" }, { value: "detailed", label: "Detailed" }];

export function Chip({ active, children, onClick }: { active?: boolean; children: React.ReactNode; onClick: () => void }) {
  return (
    <button type="button" aria-pressed={active} onClick={onClick}
            className={cn("rounded-full border px-3 py-1 text-xs outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
              active ? "border-primary bg-primary/15 font-medium text-foreground" : "text-muted-foreground hover:bg-accent hover:text-foreground")}>
      {children}
    </button>
  );
}

/** Tone (with a custom option) and length. Shown before writing and again after, so the reply can be rewritten in another tone or length. */
export function ToneLength({ tone, onTone, customTone, onCustomTone, length, onLength }: {
  tone: ReplyTone; onTone: (t: ReplyTone) => void; customTone: string | null; onCustomTone: (t: string | null) => void; length: ReplyLength; onLength: (l: ReplyLength) => void;
}) {
  const custom = customTone !== null;
  return (
    <div className="space-y-3">
      <div role="group" aria-label="Tone" className="space-y-1.5">
        <p className="text-xs font-medium text-muted-foreground">Tone</p>
        <div className="flex flex-wrap gap-1.5">
          {TONES.map((t) => <Chip key={t.value} active={!custom && tone === t.value} onClick={() => { onCustomTone(null); onTone(t.value); }}>{t.label}</Chip>)}
          <Chip active={custom} onClick={() => onCustomTone(custom ? null : "")}>Custom…</Chip>
        </div>
        {custom && (
          <div>
            <label htmlFor="ai-reply-custom-tone" className="sr-only">Describe the tone</label>
            <Input id="ai-reply-custom-tone" value={customTone ?? ""} maxLength={120} placeholder="Describe the tone, e.g. warm but brief, suitable for a client" onChange={(e) => onCustomTone(e.target.value)} />
          </div>
        )}
      </div>
      <div role="group" aria-label="Length" className="space-y-1.5">
        <p className="text-xs font-medium text-muted-foreground">Length</p>
        <div className="flex gap-1.5">{LENGTHS.map((l) => <Chip key={l.value} active={length === l.value} onClick={() => onLength(l.value)}>{l.label}</Chip>)}</div>
      </div>
    </div>
  );
}
