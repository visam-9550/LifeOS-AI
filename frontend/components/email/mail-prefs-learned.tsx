"use client";

import { useState } from "react";
import { Brain, Trash2, TrendingDown, TrendingUp } from "lucide-react";
import { toast } from "sonner";
import { errorMessage, Spinner } from "@/components/finance/ui-states";
import { Button } from "@/components/ui/button";
import { forgetLearned } from "@/services/email-priority";
import type { LearnedItem, PreferencesOut } from "@/types/email-priority";

/**
 * What the app learned from the user's corrections, in plain words. Nothing is hidden: each item says what it is based on and whether it is applied,
 * and can be removed. Learning never goes against a setting the user chose, and it can be switched off.
 */
export function LearnedPanel({ items, enabled, onToggle, accountId, onChange }: {
  items: LearnedItem[]; enabled: boolean; onToggle: (on: boolean) => void; accountId?: string; onChange: (out: PreferencesOut) => void;
}) {
  const [busy, setBusy] = useState<string | null>(null);

  async function forget(kind?: "sender" | "category", key?: string) {
    setBusy(key ?? "all");
    try {
      onChange(await forgetLearned({ kind, key, accountId }));
      toast.success(key ? "That item is no longer used." : "Everything learned was forgotten.");
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-3">
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-1" checked={enabled} onChange={(e) => onToggle(e.target.checked)} />
        <span><span className="font-medium">Learn from my corrections.</span> <span className="text-muted-foreground">When I repeatedly mark a sender or kind of email important (or not), rank similar mail one level up (or down). My own settings above always win.</span></span>
      </label>
      {items.length === 0 ? (
        <p className="flex items-center gap-2 rounded-lg bg-muted/40 p-3 text-xs text-muted-foreground"><Brain className="size-4 shrink-0" aria-hidden />Nothing learned yet. After a few corrections, the patterns show up here for you to review.</p>
      ) : (
        <ul className="divide-y rounded-xl border bg-card shadow-xs" aria-label="Learned from your corrections">
          {items.map((i) => (
            <li key={`${i.kind}:${i.key}`} className="flex flex-wrap items-center gap-2 px-3 py-2 text-sm">
              {i.direction === "up" ? <TrendingUp className="size-4 shrink-0 text-emerald-600" aria-label="Ranked higher" /> : <TrendingDown className="size-4 shrink-0 text-amber-600" aria-label="Ranked lower" />}
              <div className="min-w-0 flex-1">
                <p className="break-all font-medium">{i.kind === "sender" ? "Sender" : "Kind of email"}: {i.key.replace(/_/g, " ")}</p>
                <p className="text-xs text-muted-foreground">{i.note}</p>
              </div>
              <Button type="button" variant="ghost" size="sm" disabled={busy !== null} onClick={() => forget(i.kind, i.key)}>{busy === i.key ? <Spinner label="Removing" /> : <><Trash2 />Stop using</>}</Button>
            </li>
          ))}
        </ul>
      )}
      {items.length > 0 && <Button type="button" variant="outline" size="sm" disabled={busy !== null} onClick={() => forget()}>{busy === "all" ? <Spinner label="Forgetting" /> : "Forget everything learned"}</Button>}
    </div>
  );
}
