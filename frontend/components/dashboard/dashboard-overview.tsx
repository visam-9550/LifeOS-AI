"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowRight, ArrowUpRight, CalendarDays, Flame, GraduationCap, Inbox, ListChecks, Mail, MessageSquare, Reply, Sparkles, Wallet } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useAsync } from "@/hooks/use-async";
import { relativeTime } from "@/lib/format";
import { formatMoney } from "@/lib/money";
import { cn } from "@/lib/utils";
import { getHealth } from "@/services/assistant";
import { addDays, clockLabel, isAllDayRow, minutesOf, todayIn } from "@/lib/calendar-dates";
import { getCalendarStatus, listEvents } from "@/services/calendar";
import { getMailCounts } from "@/services/email";
import { getSummary } from "@/services/finance";
import { getOverview } from "@/services/learning";
import { useAuthStore } from "@/stores/auth-store";
import { useConversationStore } from "@/stores/conversation-store";
import type { HealthResponse } from "@/types";

function greeting(hour: number): string {
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

/** A module card: title row with a link into the module, then its body (numbers, empty state or error). */
function ModuleCard({ title, href, icon: Icon, children, className }: { title: string; href: string; icon: typeof Wallet; children: React.ReactNode; className?: string }) {
  return (
    <section aria-label={title} className={cn("surface-card surface-card-hover flex flex-col p-5", className)}>
      <div className="mb-4 flex items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-[15px] font-semibold">
          <span className="flex size-8 items-center justify-center rounded-lg bg-muted"><Icon className="size-4 text-foreground/80" aria-hidden /></span>
          {title}
        </h2>
        <Link href={href} className="flex items-center gap-0.5 rounded text-xs font-medium text-muted-foreground transition-colors hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring">
          Open<ArrowUpRight className="size-3.5" aria-hidden />
        </Link>
      </div>
      <div className="flex flex-1 flex-col">{children}</div>
    </section>
  );
}

function Stat({ label, value, tone, icon: Icon }: { label: string; value: React.ReactNode; tone?: "income" | "expense" | "gold"; icon?: typeof Inbox }) {
  return (
    <div className="min-w-0">
      <p className="flex items-center gap-1.5 text-xs text-muted-foreground">{Icon && <Icon className="size-3.5" aria-hidden />}{label}</p>
      <p className={cn("mt-0.5 text-base font-semibold tabular-nums [overflow-wrap:anywhere] sm:text-lg",
        tone === "income" && "text-success", tone === "expense" && "text-destructive", tone === "gold" && "text-gold-ink")}>{value}</p>
    </div>
  );
}

function CardMessage({ children, href, action }: { children: React.ReactNode; href?: string; action?: string }) {
  return (
    <div className="flex flex-1 flex-col items-start justify-center gap-3 text-sm text-muted-foreground">
      <p>{children}</p>
      {href && action && <Button asChild variant="secondary" size="sm"><Link href={href}>{action}</Link></Button>}
    </div>
  );
}

function CardLoading() {
  return <div className="grid grid-cols-3 gap-3" aria-busy="true" aria-label="Loading">{[0, 1, 2].map((i) => <div key={i} className="space-y-2"><Skeleton className="h-3 w-14" /><Skeleton className="h-6 w-20" /></div>)}</div>;
}

function FinanceCard() {
  const s = useAsync((signal) => getSummary("month", signal), []);
  const cur = s.data?.currencies[0];
  return (
    <ModuleCard title="Finance · this month" href="/finance" icon={Wallet}>
      {s.loading && !s.data ? <CardLoading /> : s.error ? <CardMessage>Finance numbers couldn’t be loaded right now.</CardMessage>
        : !cur ? <CardMessage href="/finance?tab=transactions" action="Add a transaction">No transactions recorded this month yet.</CardMessage> : (
          <>
            <div className="grid grid-cols-2 gap-3 2xl:grid-cols-3">
              <Stat label="Income" value={formatMoney(cur.income, cur.currency)} tone="income" />
              <Stat label="Expenses" value={formatMoney(cur.expense, cur.currency)} tone="expense" />
              <Stat label="Net" value={formatMoney(cur.net, cur.currency)} tone="gold" />
            </div>
            {cur.top_categories.length > 0 && (
              <ul className="mt-4 space-y-2 border-t pt-4" aria-label="Top spending categories">
                {cur.top_categories.slice(0, 3).map((c) => (
                  <li key={c.category} className="space-y-1 text-xs">
                    <div className="flex justify-between gap-2"><span className="truncate capitalize">{c.category}</span><span className="tabular-nums text-muted-foreground">{formatMoney(c.amount, cur.currency)}</span></div>
                    <div className="h-1.5 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-gold transition-[width] duration-500" style={{ width: `${Math.min(100, Math.max(2, c.percent))}%` }} /></div>
                  </li>
                ))}
              </ul>
            )}
            {s.data!.currencies.length > 1 && <p className="mt-3 text-xs text-muted-foreground">Showing {cur.currency}; {s.data!.currencies.length - 1} more currenc{s.data!.currencies.length > 2 ? "ies" : "y"} in Finance.</p>}
          </>
        )}
    </ModuleCard>
  );
}

function EmailCard() {
  const c = useAsync((signal) => getMailCounts({}, signal), []);
  const fmt = (n: number | null | undefined) => (n === null || n === undefined ? "—" : n.toLocaleString());
  return (
    <ModuleCard title="Email" href="/email?tab=mail" icon={Mail}>
      {c.loading && !c.data ? <CardLoading /> : c.error || !c.data ? <CardMessage href="/email" action="Connect Gmail">Connect a Gmail account to see your inbox, action items and follow-ups here.</CardMessage> : (
        <>
          <div className="grid grid-cols-3 gap-3">
            <Stat label="Unread" icon={Inbox} value={fmt(c.data.mailbox.inbox_unread)} />
            <Stat label="Action items" icon={ListChecks} value={fmt(c.data.action_items)} tone={c.data.action_items ? "gold" : undefined} />
            <Stat label="Follow-ups" icon={Reply} value={fmt(c.data.follow_ups)} />
          </div>
          <p className="mt-4 truncate border-t pt-4 text-xs text-muted-foreground">{c.data.account}</p>
        </>
      )}
    </ModuleCard>
  );
}

function CalendarCard() {
  const c = useAsync(async (signal) => {
    const status = await getCalendarStatus(signal);
    if (!status.connected) return { connected: false as const, items: [] };
    const today = todayIn(status.time_zone);
    const list = await listEvents(today, addDays(today, 1), {}, signal);
    return { connected: true as const, items: list.items };
  }, []);
  const items = c.data?.items ?? [];
  return (
    <ModuleCard title="Today’s schedule" href="/calendar?view=day" icon={CalendarDays}>
      {c.loading && !c.data ? <CardLoading /> : c.error || !c.data ? <CardMessage>Your calendar couldn’t be loaded right now.</CardMessage>
        : !c.data.connected ? <CardMessage href="/calendar" action="Connect Google Calendar">Connect Google Calendar to see today’s meetings here.</CardMessage>
        : items.length === 0 ? <CardMessage>Nothing scheduled for today.</CardMessage> : (
          <ul className="space-y-2" aria-label="Today’s events">
            {items.slice(0, 5).map((ev) => (
              <li key={ev.calendar_id + ev.id} className="flex items-center gap-3 text-sm">
                <span className="h-8 w-1 shrink-0 rounded-full" style={{ background: ev.color }} aria-hidden />
                <span className="w-16 shrink-0 text-xs tabular-nums text-muted-foreground">{isAllDayRow(ev) ? "All day" : clockLabel(minutesOf(ev.start))}</span>
                <span className="min-w-0 truncate font-medium">{ev.title}</span>
              </li>
            ))}
            {items.length > 5 && <li className="pl-4 text-xs text-muted-foreground">+{items.length - 5} more</li>}
          </ul>
        )}
    </ModuleCard>
  );
}

function LearningCard() {
  const o = useAsync((signal) => getOverview(signal), []);
  const active = (o.data?.roadmaps ?? []).filter((r) => r.status !== "archived").slice(0, 3);
  return (
    <ModuleCard title="Learning" href="/learning" icon={GraduationCap}>
      {o.loading && !o.data ? <CardLoading /> : o.error || !o.data ? <CardMessage href="/learning" action="Set up learning">Set up your learning profile to track goals, roadmaps and streaks.</CardMessage> : (
        <>
          <div className="grid grid-cols-3 gap-3">
            <Stat label="Streak" icon={Flame} value={`${o.data.streak_days} day${o.data.streak_days === 1 ? "" : "s"}`} tone={o.data.streak_days ? "gold" : undefined} />
            <Stat label="Active days (30)" value={o.data.active_days_last_30} />
            <Stat label="Verified skills" value={o.data.verified_skills} />
          </div>
          {active.length > 0 ? (
            <ul className="mt-4 space-y-2.5 border-t pt-4" aria-label="Roadmap progress">
              {active.map((r) => (
                <li key={r.id} className="space-y-1 text-xs">
                  <div className="flex justify-between gap-2"><span className="truncate font-medium">{r.topic}</span><span className="tabular-nums text-muted-foreground">{Math.round(r.percent)}%</span></div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-muted" role="progressbar" aria-label={`${r.topic} progress`} aria-valuenow={Math.round(r.percent)} aria-valuemin={0} aria-valuemax={100}>
                    <div className="h-full rounded-full bg-gold transition-[width] duration-500" style={{ width: `${Math.min(100, r.percent)}%` }} />
                  </div>
                </li>
              ))}
            </ul>
          ) : <p className="mt-4 border-t pt-4 text-xs text-muted-foreground">No roadmap yet — create one from a learning goal.</p>}
        </>
      )}
    </ModuleCard>
  );
}

export function DashboardOverview() {
  const user = useAuthStore((s) => s.user);
  const recent = useConversationStore((s) => s.items).slice(0, 5);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [today] = useState(() => new Date());

  useEffect(() => {
    getHealth().then(setHealth).catch(() => setHealth(null));
  }, []);

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-4 sm:p-8">
      <header className="flex flex-col gap-1 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1">
          <p className="eyebrow" suppressHydrationWarning>{today.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })}</p>
          <h1 className="page-title">Welcome{user ? `, ${user.full_name.split(" ")[0]}` : ""}</h1>
          <p className="page-subtitle" suppressHydrationWarning>{greeting(today.getHours())} — here’s where things stand across your workspace.</p>
        </div>
      </header>

      {health && !health.llm_configured && (
        <div role="alert" className="flex gap-3 rounded-xl border border-warning/40 bg-warning/10 p-4 text-sm">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
          <p>The AI provider ({health.llm_provider}) isn’t configured on the server yet, so the assistant can’t answer. Add the API key to <code className="rounded bg-muted px-1">backend/.env</code> and restart the backend.</p>
        </div>
      )}

      {/* The one special AI section: charcoal with a restrained gold glow. */}
      <section className="relative overflow-hidden rounded-2xl bg-charcoal p-6 text-[#fafaf9] shadow-sm sm:p-7 dark:bg-[#111113] dark:ring-1 dark:ring-[#d4a84f]/25">
        <div className="pointer-events-none absolute -top-24 -right-16 size-72 rounded-full bg-[#d4a84f]/20 blur-3xl" aria-hidden />
        <div className="relative flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-4">
            <span className="gold-gradient flex size-11 shrink-0 items-center justify-center rounded-xl text-charcoal shadow"><Sparkles className="size-5" aria-hidden /></span>
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-lg font-semibold">Central AI Assistant</h2>
                {health?.llm_configured && <span className="inline-flex items-center gap-1.5 rounded-full border border-[#d4a84f]/30 bg-[#d4a84f]/10 px-2 py-0.5 text-[11px] font-medium text-[#e9c779]"><span className="size-1.5 rounded-full bg-[#22c55e]" aria-hidden />Online</span>}
              </div>
              <p className="max-w-xl text-sm text-[#d4d4d8]">Ask in plain language — log an expense, plan your learning, find important mail or draft a reply. The assistant routes it to the right agent and shows you how it understood the request.</p>
            </div>
          </div>
          <Button asChild className="shrink-0"><Link href="/assistant">Open assistant<ArrowRight /></Link></Button>
        </div>
      </section>

      <div className="grid gap-4 md:grid-cols-2">
        <CalendarCard />
        <FinanceCard />
        <EmailCard />
        <LearningCard />
      </div>

      <section aria-labelledby="recent-heading" className="surface-card overflow-hidden">
        <div className="flex items-center justify-between border-b px-5 py-3.5">
          <h2 id="recent-heading" className="text-[15px] font-semibold">Recent conversations</h2>
          <Badge variant="ai"><Sparkles className="size-3" aria-hidden />AI</Badge>
        </div>
        {recent.length === 0 ? (
          <p className="p-8 text-center text-sm text-muted-foreground">No conversations yet — open the assistant to start one.</p>
        ) : (
          <ul className="divide-y">
            {recent.map((c) => (
              <li key={c.id}>
                <Link href={`/assistant?c=${c.id}`} className="flex items-center gap-3 px-5 py-3 outline-none transition-colors hover:bg-accent/60 focus-visible:bg-accent/60">
                  <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-muted"><MessageSquare className="size-4 text-muted-foreground" aria-hidden /></span>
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
    </div>
  );
}
