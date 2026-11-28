"use client";

import { useState } from "react";
import { Plus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import type { PrefOption } from "@/types/email-priority";

/** Pick several options from a fixed list. Each chip is a real toggle button (keyboard and screen-reader friendly). */
export function ChipToggle({ label, options, selected, onChange }: { label: string; options: PrefOption[]; selected: string[]; onChange: (next: string[]) => void }) {
  const flip = (key: string) => onChange(selected.includes(key) ? selected.filter((k) => k !== key) : [...selected, key]);
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-1.5">
      {options.map((o) => {
        const on = selected.includes(o.key);
        return (
          <button key={o.key} type="button" aria-pressed={on} onClick={() => flip(o.key)}
                  className={cn("rounded-full border px-3 py-1.5 text-left text-xs outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
                    on ? "border-primary bg-primary/15 font-medium text-foreground" : "text-muted-foreground hover:bg-accent hover:text-foreground")}>
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

/** A list of short texts the user types in (press Enter or comma to add). Used for keywords and custom categories. */
export function TagInput({ id, label, values, onChange, placeholder, max = 30 }: { id: string; label: string; values: string[]; onChange: (next: string[]) => void; placeholder?: string; max?: number }) {
  const [text, setText] = useState("");
  function add() {
    const parts = text.split(",").map((t) => t.trim()).filter(Boolean);
    if (parts.length === 0) return;
    const next = [...values];
    for (const p of parts) if (!next.some((v) => v.toLowerCase() === p.toLowerCase()) && next.length < max) next.push(p.slice(0, 80));
    onChange(next);
    setText("");
  }
  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        <label htmlFor={id} className="sr-only">{label}</label>
        <Input id={id} value={text} placeholder={placeholder} maxLength={80} onChange={(e) => setText(e.target.value)}
               onKeyDown={(e) => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(); } }} />
        <Button type="button" variant="outline" aria-label={`Add to ${label.toLowerCase()}`} onClick={add} disabled={!text.trim() || values.length >= max}><Plus />Add</Button>
      </div>
      {values.length > 0 && (
        <ul className="flex flex-wrap gap-1.5" aria-label={label}>
          {values.map((v) => (
            <li key={v} className="inline-flex items-center gap-1 rounded-full border bg-muted/50 py-0.5 pl-3 pr-1 text-xs">
              {v}
              <button type="button" aria-label={`Remove ${v}`} onClick={() => onChange(values.filter((x) => x !== v))}
                      className="rounded-full p-0.5 text-muted-foreground outline-none hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"><X className="size-3" /></button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function PrefSection({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <section className="space-y-2.5 border-b pb-5 last:border-b-0">
      <div>
        <h3 className="text-sm font-semibold">{title}</h3>
        {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
      </div>
      {children}
    </section>
  );
}
