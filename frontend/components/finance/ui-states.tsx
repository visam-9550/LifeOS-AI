"use client";

import { AlertTriangle, Info, Loader2, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/services/api-client";

export function LoadingBlock({ lines = 3, label = "Loading" }: { lines?: number; label?: string }) {
  return (
    <div role="status" aria-busy="true" aria-label={label} className="space-y-3">
      {Array.from({ length: lines }, (_, i) => <Skeleton key={i} className="h-12 w-full" />)}
      <span className="sr-only">{label}…</span>
    </div>
  );
}

export function Spinner({ label }: { label: string }) {
  return <span role="status" className="inline-flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" aria-hidden />{label}</span>;
}

export function EmptyState({ title, hint, action }: { title: string; hint?: string; action?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed p-8 text-center">
      <p className="font-medium">{title}</p>
      {hint && <p className="max-w-md text-sm text-muted-foreground">{hint}</p>}
      {action}
    </div>
  );
}

/** Human-readable message for any failure; the server's own (already user-safe) message is used when there is one. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return "Something went wrong. Please try again.";
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-start gap-3 rounded-xl border border-destructive/40 bg-destructive/5 p-4 text-sm sm:flex-row sm:items-center">
      <AlertTriangle className="size-4 shrink-0 text-destructive" aria-hidden />
      <p className="flex-1">{errorMessage(error)}</p>
      {onRetry && <Button type="button" variant="outline" size="sm" onClick={onRetry}><RefreshCw />Try again</Button>}
    </div>
  );
}

/** Facts the backend wants the reader to know: assumptions, missing data, limits. Shown, never hidden. */
export function Notes({ notes }: { notes: string[] }) {
  if (!notes.length) return null;
  return (
    <ul className="space-y-1.5 rounded-lg bg-muted/50 p-3 text-xs text-muted-foreground" aria-label="Notes about this data">
      {notes.map((n) => <li key={n} className="flex gap-2"><Info className="mt-0.5 size-3.5 shrink-0" aria-hidden /><span>{n}</span></li>)}
    </ul>
  );
}

export function SectionCard({ title, description, actions, children }: { title: string; description?: string; actions?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="space-y-4 rounded-2xl border bg-card p-5 shadow-xs">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-semibold">{title}</h2>
          {description && <p className="text-sm text-muted-foreground">{description}</p>}
        </div>
        {actions}
      </header>
      {children}
    </section>
  );
}
