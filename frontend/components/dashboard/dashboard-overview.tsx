"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowRight, MessageSquare, Sparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { relativeTime } from "@/lib/format";
import { getHealth } from "@/services/assistant";
import { useAuthStore } from "@/stores/auth-store";
import { useConversationStore } from "@/stores/conversation-store";
import type { HealthResponse } from "@/types";

const UPCOMING_AGENTS = ["Planner", "Finance", "Learning", "Email", "Calendar", "Memory", "Research", "Shopping"];

export function DashboardOverview() {
  const user = useAuthStore((s) => s.user);
  const recent = useConversationStore((s) => s.items).slice(0, 5);
  const [health, setHealth] = useState<HealthResponse | null>(null);

  useEffect(() => {
    getHealth().then(setHealth).catch(() => setHealth(null));
  }, []);

  return (
    <div className="mx-auto max-w-4xl space-y-8 p-6 sm:p-10">
      <header className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Welcome{user ? `, ${user.full_name.split(" ")[0]}` : ""}</h1>
        <p className="text-muted-foreground">Your personal AI workspace.</p>
      </header>

      {health && !health.llm_configured && (
        <div role="alert" className="flex gap-3 rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-sm">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber-600" aria-hidden />
          <p>The AI provider ({health.llm_provider}) isn’t configured on the server yet, so the assistant can’t answer. Add the API key to <code className="rounded bg-muted px-1">backend/.env</code> and restart the backend.</p>
        </div>
      )}

      <section className="flex flex-col items-start gap-4 rounded-2xl border bg-card p-6 shadow-xs sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-4">
          <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-primary text-primary-foreground"><Sparkles className="size-5" aria-hidden /></span>
          <div>
            <h2 className="font-semibold">Central AI Assistant</h2>
            <p className="text-sm text-muted-foreground">Ask anything in plain language and see how LifeOS AI interprets it.</p>
          </div>
        </div>
        <Button asChild><Link href="/assistant">Open assistant<ArrowRight /></Link></Button>
      </section>

      <section aria-labelledby="recent-heading" className="space-y-3">
        <h2 id="recent-heading" className="text-sm font-semibold text-muted-foreground">Recent conversations</h2>
        {recent.length === 0 ? (
          <p className="rounded-xl border border-dashed p-6 text-center text-sm text-muted-foreground">No conversations yet — open the assistant to start one.</p>
        ) : (
          <ul className="divide-y rounded-xl border bg-card">
            {recent.map((c) => (
              <li key={c.id}>
                <Link href={`/assistant?c=${c.id}`} className="flex items-center gap-3 px-4 py-3 outline-none hover:bg-accent/50 focus-visible:ring-2 focus-visible:ring-ring">
                  <MessageSquare className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{c.title}</span>
                    {c.last_message_preview && <span className="block truncate text-xs text-muted-foreground">{c.last_message_preview}</span>}
                  </span>
                  <span className="shrink-0 text-xs text-muted-foreground">{relativeTime(c.last_message_at ?? c.updated_at)}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="agents-heading" className="space-y-3">
        <h2 id="agents-heading" className="text-sm font-semibold text-muted-foreground">Specialist agents</h2>
        <p className="text-sm text-muted-foreground">The assistant already recognises requests for these agents and prepares a handoff. The agents themselves arrive in later modules.</p>
        <ul className="flex flex-wrap gap-2">
          {UPCOMING_AGENTS.map((a) => <li key={a}><Badge variant="outline">{a} · coming soon</Badge></li>)}
        </ul>
      </section>
    </div>
  );
}
