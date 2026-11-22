"use client";

import { useEffect, useRef } from "react";
import { cn } from "@/lib/utils";

/** Read-only code with line numbers; `highlight` (1-based) marks and scrolls to the referenced line. */
export function CodeView({ code, highlight, label = "Submitted code" }: { code: string; highlight?: number | null; label?: string }) {
  const lines = code.split("\n");
  const mark = useRef<HTMLDivElement>(null);
  useEffect(() => { mark.current?.scrollIntoView?.({ block: "nearest" }); }, [highlight]);
  return (
    <div role="region" aria-label={label} tabIndex={0} className="max-h-80 overflow-auto rounded-lg border bg-muted/40 py-2 font-mono text-xs">
      {lines.map((l, i) => {
        const n = i + 1;
        const on = highlight === n;
        return (
          <div key={n} ref={on ? mark : undefined} data-highlight={on || undefined} aria-current={on ? "true" : undefined}
               className={cn("flex gap-3 px-3", on && "bg-[color-mix(in_srgb,var(--viz-warning)_25%,transparent)] font-semibold")}>
            <span aria-hidden className="w-8 shrink-0 select-none text-right tabular-nums text-muted-foreground">{n}</span>
            <code className="whitespace-pre">{l || " "}</code>
          </div>
        );
      })}
    </div>
  );
}
