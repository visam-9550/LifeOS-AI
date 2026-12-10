"use client";

import { useEffect, useRef, useState } from "react";
import { Check, CircleAlert, Clock, Loader2, ShieldCheck, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/services/api-client";
import { cancelExecution, confirmExecution, getExecution } from "@/services/executions";
import { cn } from "@/lib/utils";
import type { Execution } from "@/types";

function errorText(e: unknown): string {
  return e instanceof ApiError ? e.message : "That didn't go through. Check your connection and try again.";
}

/**
 * Shown under a reply that is waiting for the user's approval (e.g. cancelling an event or sending an email). Nothing happens until Confirm is
 * pressed; the server only accepts the confirmation for exactly the plan shown (plan hash). After a decision the card shows the real outcome
 * reported by the server, step by step. Opening an old conversation re-checks the status, so a stale "waiting" card is never shown.
 */
export function ExecutionCard({ execution, onChange }: { execution: Execution; onChange: (next: Execution) => void }) {
  const [busy, setBusy] = useState<"confirm" | "cancel" | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const checked = useRef(false);
  const waiting = execution.status === "AWAITING_CONFIRMATION";

  useEffect(() => {
    if (checked.current || !waiting) return;
    checked.current = true;
    const controller = new AbortController();
    getExecution(execution.id, controller.signal).then((fresh) => { if (fresh.status !== execution.status) onChange(fresh); }).catch(() => undefined);
    return () => controller.abort();
  }, [execution.id, execution.status, waiting, onChange]);

  async function decide(kind: "confirm" | "cancel") {
    setBusy(kind);
    setFailure(null);
    try {
      onChange(kind === "confirm" ? await confirmExecution(execution.id, execution.plan_hash ?? "") : await cancelExecution(execution.id));
    } catch (e) {
      setFailure(errorText(e));
      if (e instanceof ApiError && (e.status === 409 || e.status === 410)) {
        getExecution(execution.id).then(onChange).catch(() => undefined); // expired or already decided: show what really happened
      }
    } finally {
      setBusy(null);
    }
  }

  const steps = execution.steps;
  if (waiting) {
    const expires = execution.confirmation_expires_at ? new Date(execution.confirmation_expires_at) : null;
    return (
      <div className="surface-ai mt-3 space-y-3 p-3.5 text-sm" role="group" aria-label="Confirm this action">
        <p className="flex items-center gap-2 font-medium"><ShieldCheck className="size-4 text-gold-ink" aria-hidden />Nothing has been done yet. Please review:</p>
        <ul className="space-y-1.5">
          {steps.map((s) => <li key={s.step_id} className="flex gap-2"><span className="mt-2 size-1.5 shrink-0 rounded-full bg-gold" aria-hidden />{s.description}</li>)}
        </ul>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={() => void decide("confirm")} disabled={!!busy || !execution.plan_hash}>
            {busy === "confirm" ? <Loader2 className="animate-spin" /> : <Check />}Confirm
          </Button>
          <Button size="sm" variant="secondary" onClick={() => void decide("cancel")} disabled={!!busy}>
            {busy === "cancel" ? <Loader2 className="animate-spin" /> : <X />}Cancel
          </Button>
          {expires && <span className="flex items-center gap-1 text-xs text-muted-foreground"><Clock className="size-3.5" aria-hidden />Expires at {expires.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>}
        </div>
        {failure && <p role="alert" className="text-xs text-destructive">{failure}</p>}
      </div>
    );
  }

  // Decided: the server's own outcome
  const head = {
    COMPLETED: { text: "Done", icon: Check, cls: "text-success" },
    PARTIALLY_COMPLETED: { text: "Partly done", icon: CircleAlert, cls: "text-warning" },
    FAILED: { text: "Couldn't complete", icon: CircleAlert, cls: "text-destructive" },
    CANCELLED: { text: "Cancelled. Nothing was changed.", icon: X, cls: "text-muted-foreground" },
    EXPIRED: { text: "This confirmation expired, so nothing was done.", icon: Clock, cls: "text-muted-foreground" },
  }[execution.status as string] ?? { text: "In progress", icon: Loader2, cls: "text-muted-foreground" };
  const Icon = head.icon;
  const showSteps = ["COMPLETED", "PARTIALLY_COMPLETED", "FAILED"].includes(execution.status);
  return (
    <div className="mt-3 space-y-2 rounded-xl border bg-muted/30 p-3.5 text-sm" role="status">
      <p className={cn("flex items-center gap-2 font-medium", head.cls)}><Icon className="size-4" aria-hidden />{head.text}</p>
      {showSteps && (
        <ul className="space-y-1.5">
          {steps.map((s) => (
            <li key={s.step_id} className="flex gap-2">
              {s.status === "SUCCEEDED" ? <Check className="mt-0.5 size-4 shrink-0 text-success" aria-label="Done" />
                : s.status === "FAILED" ? <X className="mt-0.5 size-4 shrink-0 text-destructive" aria-label="Failed" />
                : <span className="mt-0.5 size-4 shrink-0 text-center text-muted-foreground" aria-label="Skipped">–</span>}
              <span className="min-w-0 break-words whitespace-pre-wrap">{s.status === "FAILED" ? `${s.description}: ${s.error_message ?? "failed"}` : s.summary ?? s.description}</span>
            </li>
          ))}
        </ul>
      )}
      {execution.status === "FAILED" && execution.error_message && !steps.some((s) => s.error_message) && <p className="text-destructive">{execution.error_message}</p>}
    </div>
  );
}
