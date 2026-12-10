"use client";

import { useState } from "react";
import { CalendarDays, ChevronLeft, ChevronRight, Info, Sparkles, Users, Wand2 } from "lucide-react";
import { toast } from "sonner";
import { TaskRow } from "@/components/planner/task-row";
import { ErrorState, LoadingBlock, Spinner, errorMessage } from "@/components/finance/ui-states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAsync } from "@/hooks/use-async";
import { useUpdateProfile } from "@/hooks/use-session";
import { addDays, dayLabel } from "@/lib/calendar-dates";
import { minutesLabel } from "@/lib/planner";
import { cn } from "@/lib/utils";
import { completeTask, getDayPlan, getOverview, listTasks, planDay } from "@/services/planner";
import type { DayPlan, PlanBlock, Task } from "@/types/planner";

function Stat({ label, value, tone }: { label: string; value: number; tone?: "bad" }) {
  return (
    <div className="rounded-xl border bg-card px-4 py-3 shadow-xs">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className={cn("text-2xl font-semibold tabular-nums", tone === "bad" && value > 0 && "text-destructive")}>{value}</p>
    </div>
  );
}

const KIND_STYLE: Record<PlanBlock["kind"], string> = {
  task: "border-gold/40 bg-ai/60",
  event: "border-info/30 bg-info/10",
  fixed: "border-border bg-muted/60",
};

function Timeline({ plan, onOpenTask }: { plan: DayPlan; onOpenTask: (id: string) => void }) {
  if (!plan.blocks.length) return <p className="rounded-xl border border-dashed p-6 text-center text-sm text-muted-foreground">Nothing scheduled for this day.</p>;
  return (
    <ol className="space-y-2" aria-label={`Plan for ${plan.day_label}`}>
      {plan.blocks.map((b, i) => (
        <li key={i} className="grid grid-cols-[5.5rem_1fr] items-stretch gap-3">
          <span className="pt-2 text-right text-xs font-medium text-muted-foreground tabular-nums">{b.time.replace("-", "–")}</span>
          <button type="button" disabled={!b.task_id || b.kind === "event"} onClick={() => b.task_id && onOpenTask(b.task_id)}
                  className={cn("flex items-center gap-2 rounded-lg border px-3 py-2 text-left text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-default", KIND_STYLE[b.kind],
                    b.task_id && b.kind !== "event" && "hover:brightness-95")}>
            {b.kind === "event" ? <Users className="size-3.5 shrink-0 text-info" aria-hidden /> : b.kind === "fixed" ? <CalendarDays className="size-3.5 shrink-0 text-muted-foreground" aria-hidden /> : <Sparkles className="size-3.5 shrink-0 text-gold-ink" aria-hidden />}
            <span className="min-w-0 flex-1 truncate font-medium">{b.title}</span>
            <span className="shrink-0 text-xs text-muted-foreground">{b.kind === "event" ? "Meeting" : b.kind === "fixed" ? "Fixed time" : b.reason}</span>
          </button>
        </li>
      ))}
    </ol>
  );
}

export function TodayView({ timeZone, today, dayStart, dayEnd, nonce, onChanged, onOpen }: {
  timeZone: string; today: string; dayStart: string; dayEnd: string; nonce: number; onChanged: () => void; onOpen: (t: Task) => void;
}) {
  const [date, setDate] = useState(today);
  const [start, setStart] = useState(dayStart);
  const [end, setEnd] = useState(dayEnd);
  const [planning, setPlanning] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const updateProfile = useUpdateProfile();
  const overview = useAsync((signal) => getOverview(signal), [nonce]);
  const plan = useAsync((signal) => getDayPlan(date, signal), [date, nonce]);
  const open = useAsync((signal) => listTasks({ status: "open" }, signal), [nonce]);
  const isToday = date === today;

  async function makePlan() {
    if (end <= start) return toast.error("The day has to end after it starts.");
    setPlanning(true);
    try {
      await planDay({ date, start_time: start, end_time: end });
      if (start !== dayStart || end !== dayEnd) void updateProfile({ preferences: { planner_day_start: start, planner_day_end: end } });
      onChanged();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setPlanning(false);
    }
  }

  async function done(t: Task) {
    setBusy(t.id);
    try {
      await completeTask(t.id);
      onChanged();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  const o = overview.data;
  const p = plan.data;
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
      <section className="min-w-0 space-y-4 rounded-2xl border bg-card p-4 shadow-xs sm:p-5" aria-labelledby="plan-heading">
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="ghost" size="icon-sm" aria-label="Previous day" disabled={date <= today} onClick={() => setDate(addDays(date, -1))}><ChevronLeft /></Button>
          <h2 id="plan-heading" className="min-w-40 text-base font-semibold">{isToday ? "Today" : dayLabel(date)}<span className="ml-2 text-sm font-normal text-muted-foreground">{isToday ? dayLabel(date) : ""}</span></h2>
          <Button variant="ghost" size="icon-sm" aria-label="Next day" onClick={() => setDate(addDays(date, 1))}><ChevronRight /></Button>
          {!isToday && <Button variant="link" size="sm" onClick={() => setDate(today)}>Back to today</Button>}
        </div>

        <div className="flex flex-wrap items-end gap-2 rounded-xl bg-muted/50 p-3">
          <label className="grid gap-1 text-xs text-muted-foreground">From<Input type="time" value={start} onChange={(e) => setStart(e.target.value)} className="h-8 w-28" aria-label="Day starts" /></label>
          <label className="grid gap-1 text-xs text-muted-foreground">To<Input type="time" value={end} onChange={(e) => setEnd(e.target.value)} className="h-8 w-28" aria-label="Day ends" /></label>
          <Button onClick={() => void makePlan()} disabled={planning} className="ml-auto">
            {planning ? <Spinner label="Planning" /> : <><Wand2 />{p ? "Re-plan" : isToday ? "Plan my day" : "Plan this day"}</>}
          </Button>
          <p className="w-full text-xs text-muted-foreground">Fits your open tasks into free time around your meetings: overdue first, then due that day, then by priority.</p>
        </div>

        {plan.error && <ErrorState error={plan.error} onRetry={plan.reload} />}
        {plan.loading && !plan.data && !plan.error && <LoadingBlock lines={3} label="Loading plan" />}
        {!plan.loading && !plan.error && p === null && (
          <p className="rounded-xl border border-dashed p-6 text-center text-sm text-muted-foreground">No plan for this day yet. Press “{isToday ? "Plan my day" : "Plan this day"}”.</p>
        )}
        {p && (
          <div className="space-y-3">
            <p className="text-sm text-muted-foreground">
              {minutesLabel(p.planned_minutes) || "0 min"} of tasks planned · {minutesLabel(p.free_minutes) || "0 min"} free · {p.window.replace("-", "–")}
            </p>
            <Timeline plan={p} onOpenTask={(id) => { const t = open.data?.items.find((x) => x.id === id); if (t) onOpen(t); }} />
            {p.unscheduled.length > 0 && (
              <div className="rounded-xl border border-warning/30 bg-warning/5 p-3 text-sm">
                <p className="mb-1 font-semibold">Didn&apos;t fit</p>
                <ul className="space-y-0.5 text-muted-foreground">{p.unscheduled.map((u) => <li key={u.task_id}>{u.title} ({minutesLabel(u.minutes)}): {u.reason}</li>)}</ul>
              </div>
            )}
            {p.notes.length > 0 && (
              <ul className="space-y-1 text-xs text-muted-foreground">{p.notes.map((n) => <li key={n} className="flex gap-1.5"><Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />{n}</li>)}</ul>
            )}
          </div>
        )}
      </section>

      <aside className="space-y-4" aria-label="Today at a glance">
        {overview.error && !o && <ErrorState error={overview.error} onRetry={overview.reload} />}
        {!o && !overview.error && <LoadingBlock lines={2} label="Loading overview" />}
        {o && (
          <>
            <div className="grid grid-cols-2 gap-2">
              <Stat label="Due today" value={o.due_today} />
              <Stat label="Overdue" value={o.overdue} tone="bad" />
              <Stat label="Done today" value={o.done_today} />
              <Stat label="Done this week" value={o.done_this_week} />
            </div>
            <section className="rounded-2xl border bg-card p-4 shadow-xs" aria-labelledby="focus-heading">
              <h3 id="focus-heading" className="mb-1 text-sm font-semibold">Focus</h3>
              {o.focus.length === 0 ? <p className="py-3 text-sm text-muted-foreground">Nothing urgent. Nice.</p>
                : <ul className="-mx-2">{o.focus.map((t) => <TaskRow key={t.id} task={t} busy={busy === t.id} onToggle={() => void done(t)} onOpen={() => onOpen(t)} />)}</ul>}
            </section>
            {o.next_reminders.length > 0 && (
              <section className="rounded-2xl border bg-card p-4 shadow-xs" aria-labelledby="next-rem">
                <h3 id="next-rem" className="mb-2 text-sm font-semibold">Next reminders</h3>
                <ul className="space-y-1.5 text-sm">{o.next_reminders.map((r) => <li key={r.id}><span className="font-medium">{r.message}</span><span className="block text-xs text-muted-foreground">{r.next_run}</span></li>)}</ul>
              </section>
            )}
          </>
        )}
      </aside>
      <span className="sr-only" aria-live="polite">{timeZone}</span>
    </div>
  );
}
