"use client";

import { useState } from "react";
import { BadgeCheck, CircleHelp, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { titleCase } from "@/lib/learning-mentor-text";

export interface ScoreRow { label: string; score: number; reason: string }

/** 0-5 scores as thin ranked bars (one hue, text in ink tokens) with the reason under each and a table view of the same numbers. */
export function ScoreBars({ rows, caption, max = 5 }: { rows: ScoreRow[]; caption: string; max?: number }) {
  const [table, setTable] = useState(false);
  if (!rows.length) return null;
  const sorted = [...rows].sort((a, b) => b.score - a.score);
  return (
    <div className="space-y-3">
      <div className="flex justify-end">
        <Button type="button" variant="ghost" size="sm" aria-pressed={table} onClick={() => setTable((t) => !t)}>{table ? "Show bars" : "Show table"}</Button>
      </div>
      {table ? (
        <table className="w-full text-sm">
          <caption className="sr-only">{caption}</caption>
          <thead><tr className="text-left text-xs text-muted-foreground"><th scope="col" className="py-1 pr-3 font-medium">Dimension</th><th scope="col" className="py-1 pr-3 font-medium">Score</th><th scope="col" className="py-1 font-medium">Reason</th></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.label} className="border-t align-top"><th scope="row" className="py-1.5 pr-3 text-left font-medium">{titleCase(r.label)}</th><td className="py-1.5 pr-3 tabular-nums">{r.score} / {max}</td><td className="py-1.5 text-muted-foreground">{r.reason}</td></tr>
          ))}</tbody>
        </table>
      ) : (
        <ol className="space-y-3" aria-label={caption}>
          {sorted.map((r) => (
            <li key={r.label} className="grid gap-1" title={`${titleCase(r.label)}: ${r.score} of ${max}. ${r.reason}`}>
              <div className="flex items-baseline justify-between gap-3 text-sm">
                <span className="font-medium">{titleCase(r.label)}</span>
                <span className="shrink-0 tabular-nums text-muted-foreground">{r.score} / {max}</span>
              </div>
              <div role="img" aria-label={`${titleCase(r.label)} ${r.score} of ${max}`} className="h-2 w-full rounded-r-[4px] bg-[var(--viz-track)]">
                <div className="h-2 rounded-r-[4px] bg-[var(--viz-single)]" style={{ width: `${Math.max(0, Math.min(r.score, max)) / max * 100}%` }} />
              </div>
              {r.reason && <p className="text-xs text-muted-foreground">{r.reason}</p>}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

/** Whether a quote was found verbatim in the user's own text. Icon plus label, never colour alone. */
export function QuoteBadge({ verified }: { verified: boolean }) {
  return verified
    ? <span className="inline-flex items-center gap-1 text-xs font-medium"><BadgeCheck className="size-3.5" style={{ color: "var(--viz-good)" }} aria-hidden />Quote verified</span>
    : <span className="inline-flex items-center gap-1 text-xs font-medium text-muted-foreground"><CircleHelp className="size-3.5" aria-hidden />Quote not verified</span>;
}

export function Quote({ text, verified }: { text: string; verified: boolean }) {
  if (!text) return null;
  return (
    <blockquote className="mt-1 space-y-0.5 border-l-2 pl-3 text-xs text-muted-foreground">
      <p className="italic">“{text}”</p>
      <QuoteBadge verified={verified} />
    </blockquote>
  );
}

export function ConfirmDialog({ title, description, confirmLabel, busy, onConfirm, onClose }: {
  title: string; description: string; confirmLabel: string; busy?: boolean; onConfirm: () => void; onClose: () => void;
}) {
  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent>
        <DialogHeader><DialogTitle>{title}</DialogTitle><DialogDescription>{description}</DialogDescription></DialogHeader>
        <DialogFooter>
          <Button type="button" variant="outline" disabled={busy} onClick={onClose}>Cancel</Button>
          <Button type="button" variant="destructive" disabled={busy} onClick={onConfirm}>{busy && <Loader2 className="animate-spin" />}{confirmLabel}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function formatDate(iso: string | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}
