"use client";

import Link from "next/link";
import { AlertTriangle, Ban, Check, CircleHelp, Clock, Cloud, PenLine, Send, Sparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { errorMessage } from "@/components/finance/ui-states";
import { draftBadges, errorKind, type BadgeIcon, type BadgeTone } from "@/lib/email-drafts-helpers";
import { cn } from "@/lib/utils";
import type { Draft } from "@/types/email-drafts";

export const TONES = ["professional", "formal", "friendly", "concise", "persuasive", "polite", "technical"].map((t) => ({ value: t, label: t[0].toUpperCase() + t.slice(1) }));
export const LENGTHS = [{ value: "short", label: "Short" }, { value: "medium", label: "Medium" }, { value: "long", label: "Long" }];

const ICONS: Record<BadgeIcon, typeof Check> = { sparkles: Sparkles, pen: PenLine, cloud: Cloud, clock: Clock, send: Send, check: Check, alert: AlertTriangle, help: CircleHelp, ban: Ban };
export const TONE_CLASS: Record<BadgeTone, string> = {
  neutral: "", info: "border-sky-500/50 text-sky-800 dark:text-sky-300", good: "border-green-600/60 text-green-800 dark:text-green-300",
  warn: "border-amber-500/70 text-amber-900 dark:text-amber-300", bad: "border-destructive/60 text-destructive",
};

/** Status chips: always an icon plus text, the colour is only a reinforcement. */
export function DraftBadges({ draft }: { draft: Draft }) {
  return (
    <ul className="flex flex-wrap gap-1.5" aria-label="Draft status">
      {draftBadges(draft).map((b) => {
        const Icon = ICONS[b.icon];
        return <li key={b.key}><Badge variant="outline" title={b.title} className={cn(TONE_CLASS[b.tone])}><Icon className="size-3" aria-hidden />{b.label}</Badge></li>;
      })}
    </ul>
  );
}

/** A failed request: the server's own message, plus the way forward for the errors that have one. */
export function ErrorNotice({ error }: { error: unknown }) {
  const kind = errorKind(error);
  return (
    <div role="alert" className="space-y-1 rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm">
      <p className="flex gap-2"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden /><span>{errorMessage(error)}</span></p>
      {kind === "reauth" && <p className="pl-6">Your mail connection needs to be renewed. <Link href="/email" className="font-medium underline">Reconnect your account</Link>.</p>}
      {kind === "not_connected" && <p className="pl-6">No mail account is connected. Connect one in the <Link href="/email" className="font-medium underline">Accounts tab</Link>.</p>}
      {kind === "draft_state" && <p className="pl-6">The draft changed since you opened it. It has been reloaded.</p>}
    </div>
  );
}
