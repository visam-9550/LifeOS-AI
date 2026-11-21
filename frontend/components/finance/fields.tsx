"use client";

import * as React from "react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";

const selectClass =
  "flex h-10 w-full min-w-0 rounded-lg border border-input bg-transparent px-3 py-1 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-50";

export function Field({ id, label, error, hint, children }: { id: string; label: string; error?: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      {children}
      {hint && !error && <p className="text-xs text-muted-foreground">{hint}</p>}
      {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
    </div>
  );
}

export function TextField({ id, label, error, hint, ...props }: { id: string; label: string; error?: string; hint?: string } & React.ComponentProps<"input">) {
  return <Field id={id} label={label} error={error} hint={hint}><Input id={id} aria-invalid={!!error} {...props} /></Field>;
}

export function SelectField({ id, label, options, className, error, ...props }: { id: string; label: string; error?: string; options: { value: string; label: string }[] } & React.ComponentProps<"select">) {
  return (
    <Field id={id} label={label} error={error}>
      <select id={id} className={cn(selectClass, className)} aria-invalid={!!error} {...props}>
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    </Field>
  );
}

/** Compact select for toolbars (no label box); the label stays available to screen readers. */
export function ToolbarSelect({ label, options, className, ...props }: { label: string; options: { value: string; label: string }[] } & React.ComponentProps<"select">) {
  return (
    <select aria-label={label} className={cn(selectClass, "h-9 w-auto", className)} {...props}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
}
