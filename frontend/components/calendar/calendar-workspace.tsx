"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertTriangle, CalendarDays, ChevronLeft, ChevronRight, Eye, EyeOff, Link2Off, Plus, RefreshCw, ShieldCheck, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { CalendarFilterBar } from "@/components/calendar/calendar-filters";
import { ListView } from "@/components/calendar/calendar-list";
import { AgendaView, MonthView, TimeGridView } from "@/components/calendar/calendar-views";
import { ToolbarSelect } from "@/components/finance/fields";
import { EventDetailsContent } from "@/components/calendar/event-details";
import { EventDialogContent, type EventDraft } from "@/components/calendar/event-dialog";
import { ErrorState, LoadingBlock, Spinner, errorMessage } from "@/components/finance/ui-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { useAsync } from "@/hooks/use-async";
import {
  LIST_SPANS, VIEWS, addDays, addMonths, dayLabel, isYmd, listSpan, monthStart, rangeTitle, shift, toUtcDate, todayIn, viewRange, weekStart, weekdayShort, type CalendarView,
} from "@/lib/calendar-dates";
import { NO_FILTERS, activeFilterCount, matchesFilters, readFilters, writeFilters, type EventFilters } from "@/lib/calendar-filters";
import { oauthErrorMessage } from "@/lib/email-errors";
import { cn } from "@/lib/utils";
import { authorizeCalendar, disconnectCalendar, getCalendarStatus, listEvents } from "@/services/calendar";
import { getAgenda, setReminderCalendarSync } from "@/services/planner";
import { LIFEOS_CALENDAR, agendaToEvent } from "@/lib/calendar-lifeos";
import { Switch } from "@/components/ui/switch";
import { useAuthStore } from "@/stores/auth-store";
import type { CalendarEvent, CalendarStatus } from "@/types/calendar";

const VIEW_LABEL: Record<CalendarView, string> = { day: "Day", week: "Week", month: "Month", agenda: "Agenda", list: "All events" };
const SPAN_LABEL: Record<number, string> = { 30: "30 days", 90: "3 months", 180: "6 months", 365: "12 months" };
const HIDDEN_KEY = "lifeos.calendar.hidden";

function readHidden(): string[] {
  try { return JSON.parse(localStorage.getItem(HIDDEN_KEY) ?? "[]") as string[]; } catch { return []; }
}
function writeHidden(ids: string[]) {
  try { localStorage.setItem(HIDDEN_KEY, JSON.stringify(ids)); } catch { /* storage unavailable: the choice lasts for this visit */ }
}

// ---------------------------------------------------------------- connect
function ConnectCard({ status, onConnected }: { status: CalendarStatus; onConnected: () => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const account = status.google_accounts.length === 1 ? status.google_accounts[0] : undefined;

  async function connect(access: "read" | "read_write") {
    setBusy(access);
    setFailure(null);
    try {
      const { authorization_url } = await authorizeCalendar(access, account);
      window.location.assign(authorization_url);
    } catch (e) {
      setFailure(errorMessage(e));
      setBusy(null);
      onConnected();
    }
  }

  return (
    <div className="mx-auto max-w-2xl space-y-5 py-6">
      <section className="relative overflow-hidden rounded-2xl bg-charcoal p-6 text-[#fafaf9] sm:p-8 dark:bg-[#111113] dark:ring-1 dark:ring-[#d4a84f]/25">
        <div className="pointer-events-none absolute -top-24 -right-16 size-72 rounded-full bg-[#d4a84f]/20 blur-3xl" aria-hidden />
        <div className="relative space-y-4">
          <span className="gold-gradient flex size-12 items-center justify-center rounded-xl text-charcoal shadow"><CalendarDays className="size-6" aria-hidden /></span>
          <div className="space-y-1.5">
            <h2 className="text-xl font-semibold">Connect Google Calendar</h2>
            <p className="text-sm text-[#d4d4d8]">
              See your schedule by day, week or month, create and edit events, invite guests, and let the assistant check your availability or book time when you ask.
            </p>
          </div>
          {account ? (
            <p className="text-sm text-[#d4d4d8]">Calendar is added to <span className="font-medium text-[#e9c779]">{account}</span>, the Google account already connected for email. Its mail permission stays as it is.</p>
          ) : (
            <p className="text-sm text-[#d4d4d8]">You will sign in on Google’s own page. LifeOS connects one Google account for mail and calendar, so read-only access to Gmail is requested too.</p>
          )}
        </div>
      </section>
      {!status.configured ? (
        <div role="alert" className="flex gap-3 rounded-xl border border-warning/40 bg-warning/10 p-4 text-sm">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
          <p>Google sign-in is not set up on this server yet (no Google OAuth client is configured), so Calendar can’t be connected.</p>
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          <button type="button" onClick={() => void connect("read_write")} disabled={!!busy}
                  className="surface-card surface-card-hover flex flex-col items-start gap-2 p-5 text-left outline-none ring-gold/40 focus-visible:ring-2 disabled:opacity-60">
            <span className="flex items-center gap-2 font-semibold"><Sparkles className="size-4 text-gold-ink" aria-hidden />View and edit events <Badge variant="ai">Recommended</Badge></span>
            <span className="text-sm text-muted-foreground">Create, change and delete events, and invite guests. Changes that email guests are always confirmed by you first.</span>
            {busy === "read_write" && <Spinner label="Opening Google" />}
          </button>
          <button type="button" onClick={() => void connect("read")} disabled={!!busy}
                  className="surface-card surface-card-hover flex flex-col items-start gap-2 p-5 text-left outline-none ring-gold/40 focus-visible:ring-2 disabled:opacity-60">
            <span className="flex items-center gap-2 font-semibold"><ShieldCheck className="size-4 text-muted-foreground" aria-hidden />View only</span>
            <span className="text-sm text-muted-foreground">See your calendars and free time. LifeOS can’t change anything.</span>
            {busy === "read" && <Spinner label="Opening Google" />}
          </button>
        </div>
      )}
      {failure && <p role="alert" className="text-sm text-destructive">{failure}</p>}
    </div>
  );
}

// ---------------------------------------------------------------- reminders -> Google Calendar
/** "Add my reminders to Google Calendar": each reminder becomes a Google event with a pop-up alert, so the phone notifies even when LifeOS is closed. */
function ReminderSyncSwitch({ canWrite, onChanged }: { canWrite: boolean; onChanged: () => void }) {
  const user = useAuthStore((s) => s.user);
  const on = !!user?.preferences.sync_reminders_to_calendar;
  const [busy, setBusy] = useState(false);

  async function change(enabled: boolean) {
    setBusy(true);
    try {
      const out = await setReminderCalendarSync(enabled);
      if (user) useAuthStore.getState().setUser({ ...user, preferences: { ...user.preferences, sync_reminders_to_calendar: out.enabled } });
      toast.success(out.note ?? (enabled ? `Reminders are now in Google Calendar (${out.synced} added).` : `Reminders removed from Google Calendar (${out.synced}).`));
      onChanged();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-1 border-t pt-3">
      <div className="flex items-center justify-between gap-2">
        <label htmlFor="sync-reminders" className="text-sm font-medium">Add my reminders to Google Calendar</label>
        <Switch id="sync-reminders" checked={on} disabled={busy || (!canWrite && !on)} onCheckedChange={(v) => void change(v)} />
      </div>
      <p className="text-xs text-muted-foreground">Your phone then alerts you even when LifeOS is closed. Reminders always notify you in LifeOS.</p>
    </div>
  );
}

// ---------------------------------------------------------------- mini month
function MiniMonth({ selected, today, onPick }: { selected: string; today: string; onPick: (d: string) => void }) {
  const [month, setMonth] = useState(monthStart(selected));
  const [seen, setSeen] = useState(selected);
  if (seen !== selected) { setSeen(selected); setMonth(monthStart(selected)); } // follow the main view
  const first = weekStart(month);
  const days = Array.from({ length: 42 }, (_, i) => addDays(first, i));
  const title = new Intl.DateTimeFormat(undefined, { month: "long", year: "numeric", timeZone: "UTC" }).format(toUtcDate(month));
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <p className="text-sm font-semibold">{title}</p>
        <div className="flex">
          <Button variant="ghost" size="icon-sm" className="size-7" aria-label="Previous month" onClick={() => setMonth(addMonths(month, -1))}><ChevronLeft /></Button>
          <Button variant="ghost" size="icon-sm" className="size-7" aria-label="Next month" onClick={() => setMonth(addMonths(month, 1))}><ChevronRight /></Button>
        </div>
      </div>
      <div className="grid grid-cols-7 text-center text-[10px] font-semibold text-muted-foreground">{days.slice(0, 7).map((d) => <span key={d}>{weekdayShort(d).slice(0, 2)}</span>)}</div>
      <div className="grid grid-cols-7 gap-y-0.5">
        {days.map((d) => (
          <button key={d} type="button" onClick={() => onPick(d)} aria-label={dayLabel(d)} aria-pressed={d === selected}
                  className={cn("mx-auto flex size-7 items-center justify-center rounded-full text-xs outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
                    d === selected ? "bg-primary font-semibold text-primary-foreground" : d === today ? "font-semibold text-gold-ink ring-1 ring-gold/50" : "hover:bg-muted",
                    d.slice(0, 7) !== month.slice(0, 7) && d !== selected && "text-muted-foreground/60")}>
            {toUtcDate(d).getUTCDate()}
          </button>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- workspace
export function CalendarWorkspace() {
  const router = useRouter();
  const params = useSearchParams();
  const status = useAsync((signal) => getCalendarStatus(signal), []);
  const handled = useRef(false);

  // Back from Google: ?connected=1 or ?error=<code>. Handle once, then clear the parameters.
  useEffect(() => {
    if (handled.current) return;
    const connected = params.get("connected");
    const code = params.get("error");
    if (!connected && !code) return;
    handled.current = true;
    if (connected) { toast.success("Google Calendar is connected."); status.reload(); }
    if (code) toast.error(oauthErrorMessage(code));
    router.replace("/calendar", { scroll: false });
  }, [params, router, status]);

  return (
    <div className="mx-auto flex h-full max-w-[1500px] flex-col gap-4 p-3 sm:p-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div className="space-y-1">
          <h1 className="page-title">Calendar</h1>
          <p className="page-subtitle">Your Google Calendar. Times are shown in your profile timezone{status.data ? ` (${status.data.time_zone})` : ""}.</p>
        </div>
      </header>
      {status.loading && !status.data ? <LoadingBlock lines={4} label="Loading your calendar" />
        : status.error && !status.data ? <ErrorState error={status.error} onRetry={status.reload} />
        : status.data && !status.data.connected ? <ConnectCard status={status.data} onConnected={status.reload} />
        : status.data ? <Connected status={status.data} onDisconnected={status.reload} /> : null}
    </div>
  );
}

function Connected({ status, onDisconnected }: { status: CalendarStatus; onDisconnected: () => void }) {
  const router = useRouter();
  const params = useSearchParams();
  const tz = status.time_zone;
  const [today, setToday] = useState(() => todayIn(tz));
  useEffect(() => {
    const t = setInterval(() => setToday(todayIn(tz)), 60_000); // past midnight, "today" moves on
    return () => clearInterval(t);
  }, [tz]);
  const view = (VIEWS as string[]).includes(params.get("view") ?? "") ? (params.get("view") as CalendarView) : "week";
  const date = isYmd(params.get("date")) ? params.get("date")! : today;
  const span = listSpan(params.get("span"));
  const range = viewRange(view, date, span);
  const [nonce, setNonce] = useState(0);
  const events = useAsync((signal) => listEvents(range.start, range.end, {}, signal), [range.start, range.end, nonce]);
  // LifeOS reminders and dated tasks, shown as one extra view-only calendar (a failure just leaves them out)
  const agenda = useAsync((signal) => getAgenda(range.start, range.end, signal).catch(() => ({ items: [], time_zone: tz })), [range.start, range.end, nonce]);
  const [hidden, setHidden] = useState<string[]>(readHidden);
  const [open, setOpen] = useState<CalendarEvent | null>(null);
  const [editing, setEditing] = useState<{ event?: CalendarEvent; draft?: EventDraft } | null>(null);
  const [disconnecting, setDisconnecting] = useState(false);
  const canWrite = status.access === "read_write" && !status.needs_reauth;
  const calendars = useMemo(() => (events.data ? [...events.data.calendars, LIFEOS_CALENDAR] : []), [events.data]);
  const [filters, setFiltersState] = useState<EventFilters>(readFilters);
  const [newestFirst, setNewestFirst] = useState(false);
  const all = useMemo(() => [...(events.data?.items ?? []), ...(agenda.data?.items ?? []).map(agendaToEvent)]
    .sort((a, b) => a.start.localeCompare(b.start)), [events.data, agenda.data]);
  const visible = useMemo(() => all.filter((e) => !hidden.includes(e.calendar_id) && matchesFilters(e, filters)), [all, hidden, filters]);
  const filtering = activeFilterCount(filters) > 0 || hidden.length > 0;

  function setFilters(next: EventFilters) {
    setFiltersState(next);
    writeFilters(next);
  }
  function showAllCalendars() {
    setHidden([]);
    writeHidden([]);
  }
  function go(next: { view?: CalendarView; date?: string; span?: number }) {
    const v = next.view ?? view;
    const d = next.date ?? date;
    const sp = next.span ?? span;
    router.replace(`/calendar?view=${v}&date=${d}${v === "list" ? `&span=${sp}` : ""}`, { scroll: false });
  }
  function toggle(id: string) {
    const next = hidden.includes(id) ? hidden.filter((x) => x !== id) : [...hidden, id];
    setHidden(next);
    writeHidden(next);
  }
  function create(d: string, startMin?: number, allDay?: boolean) {
    if (!canWrite) return;
    setEditing({ draft: { date: d, startMin, allDay } });
  }
  async function reconnect() {
    try {
      const { authorization_url } = await authorizeCalendar("read_write", status.account ?? undefined);
      window.location.assign(authorization_url);
    } catch (e) { toast.error(errorMessage(e)); }
  }
  async function disconnect() {
    setDisconnecting(true);
    try {
      await disconnectCalendar();
      toast.success("Google Calendar is disconnected. Email keeps working.");
      onDisconnected();
    } catch (e) {
      toast.error(errorMessage(e));
      setDisconnecting(false);
    }
  }
  const saved = () => { setEditing(null); setOpen(null); setNonce((n) => n + 1); };

  // keyboard: t = today, arrows = previous/next, d/w/m/a = view (ignored while typing)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (e.metaKey || e.ctrlKey || e.altKey || (t && (t.closest("input, textarea, select, [contenteditable=true], [role=dialog]")))) return;
      const map: Record<string, () => void> = {
        t: () => go({ date: today }), ArrowLeft: () => go({ date: shift(view, date, -1, span) }), ArrowRight: () => go({ date: shift(view, date, 1, span) }),
        d: () => go({ view: "day" }), w: () => go({ view: "week" }), m: () => go({ view: "month" }), a: () => go({ view: "agenda" }), l: () => go({ view: "list" }),
      };
      if (map[e.key]) { e.preventDefault(); map[e.key](); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const days = view === "day" ? [date] : view === "week" ? Array.from({ length: 7 }, (_, i) => addDays(range.start, i)) : [];
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4">
      {status.needs_reauth && (
        <div role="alert" className="flex flex-wrap items-center gap-3 rounded-xl border border-warning/40 bg-warning/10 p-3 text-sm">
          <AlertTriangle className="size-4 shrink-0 text-warning" aria-hidden />
          <p className="flex-1">Your Google connection expired or was revoked. Reconnect to keep using Calendar.</p>
          <Button size="sm" onClick={() => void reconnect()}>Reconnect</Button>
        </div>
      )}

      {/* toolbar */}
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="secondary" size="sm" onClick={() => go({ date: today })}>Today</Button>
        <div className="flex">
          <Button variant="ghost" size="icon-sm" aria-label={`Previous ${view === "list" ? "period" : view}`} onClick={() => go({ date: shift(view, date, -1, span) })}><ChevronLeft /></Button>
          <Button variant="ghost" size="icon-sm" aria-label={`Next ${view === "list" ? "period" : view}`} onClick={() => go({ date: shift(view, date, 1, span) })}><ChevronRight /></Button>
        </div>
        <h2 className="order-first min-w-0 flex-1 basis-full truncate text-lg font-semibold sm:order-none sm:basis-0" aria-live="polite">{rangeTitle(view, date, span)}</h2>
        {view === "list" && (
          <>
            <input type="date" aria-label="From" value={date} onChange={(e) => { if (isYmd(e.target.value)) go({ date: e.target.value }); }}
                   className="h-9 rounded-lg border border-input bg-card px-2 text-sm shadow-xs outline-none focus-visible:border-gold focus-visible:ring-[3px] focus-visible:ring-gold/20" />
            <ToolbarSelect label="Period" value={String(span)} onChange={(e) => go({ span: Number(e.target.value) })}
                           options={LIST_SPANS.map((n) => ({ value: String(n), label: SPAN_LABEL[n] }))} />
          </>
        )}
        {events.loading && events.data && <Spinner label="Refreshing" />}
        <div role="tablist" aria-label="Calendar view" className="flex rounded-lg border bg-card p-0.5 shadow-xs">
          {VIEWS.map((v) => (
            <button key={v} type="button" role="tab" aria-selected={v === view} onClick={() => go({ view: v })}
                    className={cn("rounded-md px-2.5 py-1 text-xs font-medium transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring sm:px-3 sm:text-sm",
                      v === view ? "bg-charcoal text-[#fafaf9] dark:bg-[#3f3f46]" : "text-muted-foreground hover:bg-muted hover:text-foreground")}>
              {VIEW_LABEL[v]}
            </button>
          ))}
        </div>
        <Button variant="ghost" size="icon-sm" aria-label="Refresh" title="Refresh" onClick={() => setNonce((n) => n + 1)}><RefreshCw /></Button>
        {canWrite && <Button size="sm" onClick={() => create(view === "month" || view === "agenda" ? (date === today ? today : date) : date, 9 * 60)}><Plus />New event</Button>}
      </div>

      <div className="grid min-h-0 flex-1 gap-4 lg:grid-cols-[250px_1fr]">
        {/* side panel */}
        <aside className="hidden space-y-5 lg:block" aria-label="Calendar options">
          <div className="surface-card p-4"><MiniMonth selected={date} today={today} onPick={(d) => go({ date: d })} /></div>
          <div className="surface-card space-y-2 p-4">
            <p className="eyebrow">My calendars</p>
            {calendars.length === 0 && events.loading ? <Skeleton className="h-16" /> : (
              <ul className="space-y-0.5">
                {calendars.map((c) => {
                  const shown = !hidden.includes(c.id);
                  return (
                    <li key={c.id}>
                      <button type="button" onClick={() => toggle(c.id)} aria-pressed={shown} title={shown ? "Hide" : "Show"}
                              className="group flex w-full items-center gap-2.5 rounded-md px-2 py-1.5 text-left text-sm outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring">
                        <span className={cn("flex size-4 shrink-0 items-center justify-center rounded border-2")} style={{ borderColor: c.color, background: shown ? c.color : "transparent" }} aria-hidden />
                        <span className={cn("min-w-0 flex-1 truncate", !shown && "text-muted-foreground line-through")}>{c.name}</span>
                        {!c.writable && <span className="text-[10px] text-muted-foreground">view only</span>}
                        {shown ? <Eye className="size-3.5 text-muted-foreground opacity-0 group-hover:opacity-100" aria-hidden /> : <EyeOff className="size-3.5 text-muted-foreground" aria-hidden />}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
          <div className="surface-card space-y-2 p-4 text-sm">
            <p className="eyebrow">Connection</p>
            <p className="truncate font-medium">{status.account}</p>
            <Badge variant={status.access === "read_write" ? "success" : "pending"}>{status.access === "read_write" ? "View & edit" : "View only"}</Badge>
            {status.access === "read" && <Button variant="secondary" size="sm" className="w-full" onClick={() => void reconnect()}>Allow editing</Button>}
            <ReminderSyncSwitch canWrite={canWrite} onChanged={() => setNonce((n) => n + 1)} />
            <Button variant="ghost" size="sm" className="w-full justify-start text-muted-foreground" onClick={() => void disconnect()} disabled={disconnecting}>
              <Link2Off />Disconnect Calendar
            </Button>
          </div>
        </aside>

        {/* filters + main view */}
        <div className="flex min-h-0 min-w-0 flex-col gap-3">
        <CalendarFilterBar filters={filters} onChange={setFilters} calendars={calendars} hidden={hidden} onToggleCalendar={toggle} onShowAllCalendars={showAllCalendars}
                           shown={visible.length} total={all.length} />
        <section className="surface-card flex min-h-[520px] flex-1 flex-col overflow-hidden" aria-label={`${VIEW_LABEL[view]} view`}>
          {events.error && !events.data ? <div className="p-4"><ErrorState error={events.error} onRetry={() => setNonce((n) => n + 1)} /></div>
            : !events.data ? <div className="space-y-3 p-4"><Skeleton className="h-8 w-full" /><Skeleton className="h-64 w-full" /></div>
            : view === "month" ? <MonthView events={visible} today={today} start={range.start} focusMonth={date.slice(0, 7)} onOpen={setOpen} onCreate={canWrite ? create : undefined}
                                            onPickDay={(d) => go({ view: "day", date: d })} />
            : view === "agenda" ? <AgendaView events={visible} today={today} start={range.start} onOpen={setOpen} />
            : view === "list" ? <ListView events={visible} today={today} start={range.start} newestFirst={newestFirst} onToggleOrder={() => setNewestFirst((v) => !v)} onOpen={setOpen}
                                          filtered={filtering} onClear={() => { setFilters({ ...NO_FILTERS }); showAllCalendars(); }} />
            : <TimeGridView events={visible} today={today} days={days} timeZone={tz} onOpen={setOpen} onCreate={canWrite ? create : undefined} onPickDay={(d) => go({ view: "day", date: d })} />}
          {events.data?.truncated && <p className="border-t px-4 py-2 text-xs text-muted-foreground">Some events in this range are not shown (too many). Narrow the view to see them all.</p>}
        </section>
        </div>
      </div>

      <Dialog open={!!open && !editing} onOpenChange={(o) => { if (!o) setOpen(null); }}>
        {open && <EventDetailsContent event={open} canEdit={canWrite} onClose={() => setOpen(null)} onEdit={() => setEditing({ event: open })} onDeleted={saved} />}
      </Dialog>
      <Dialog open={!!editing} onOpenChange={(o) => { if (!o) setEditing(null); }}>
        {editing && <EventDialogContent event={editing.event} draft={editing.draft} calendars={calendars} onClose={() => setEditing(null)} onSaved={saved} />}
      </Dialog>
    </div>
  );
}
