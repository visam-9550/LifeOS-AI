// Calendar date helpers. Every date is a "YYYY-MM-DD" string in the user's PROFILE timezone (the server formats events in that zone), so the
// views never depend on the browser's own timezone. Arithmetic is done on UTC dates, which have no daylight-saving jumps.
import type { CalendarEvent } from "@/types/calendar";

export type CalendarView = "day" | "week" | "month" | "agenda" | "list";
export const VIEWS: CalendarView[] = ["day", "week", "month", "agenda", "list"];
/** How many days the "All events" list covers (the server allows up to a year). */
export const LIST_SPANS = [30, 90, 180, 365] as const;
export function listSpan(value: string | null | undefined): number {
  const n = Number(value);
  return (LIST_SPANS as readonly number[]).includes(n) ? n : 30;
}

const pad = (n: number) => String(n).padStart(2, "0");

export function toUtcDate(ymd: string): Date {
  const [y, m, d] = ymd.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d));
}

export function ymdOf(d: Date): string {
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
}

export function isYmd(value: string | null | undefined): value is string {
  return !!value && /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(toUtcDate(value).getTime());
}

export function addDays(ymd: string, n: number): string {
  const d = toUtcDate(ymd);
  d.setUTCDate(d.getUTCDate() + n);
  return ymdOf(d);
}

export function addMonths(ymd: string, n: number): string {
  const d = toUtcDate(ymd);
  const day = d.getUTCDate();
  d.setUTCDate(1);
  d.setUTCMonth(d.getUTCMonth() + n);
  const last = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)).getUTCDate();
  d.setUTCDate(Math.min(day, last));
  return ymdOf(d);
}

export function daysBetween(a: string, b: string): number {
  return Math.round((toUtcDate(b).getTime() - toUtcDate(a).getTime()) / 86_400_000);
}

/** Monday of the week containing `ymd`. */
export function weekStart(ymd: string): string {
  const dow = (toUtcDate(ymd).getUTCDay() + 6) % 7; // 0 = Monday
  return addDays(ymd, -dow);
}

export function monthStart(ymd: string): string {
  return `${ymd.slice(0, 7)}-01`;
}

/** Today in `timeZone` (IANA). */
export function todayIn(timeZone: string, now: Date = new Date()): string {
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(now);
  } catch {
    return ymdOf(new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())));
  }
}

/** Minutes since midnight now, in `timeZone`. */
export function nowMinutesIn(timeZone: string, now: Date = new Date()): number {
  try {
    const parts = new Intl.DateTimeFormat("en-GB", { timeZone, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(now);
    const h = Number(parts.find((p) => p.type === "hour")?.value ?? 0);
    const m = Number(parts.find((p) => p.type === "minute")?.value ?? 0);
    return h * 60 + m;
  } catch {
    return now.getHours() * 60 + now.getMinutes();
  }
}

/** The dates a view shows: [first, end) with `end` exclusive. Month views show whole weeks (6 rows). */
export function viewRange(view: CalendarView, ymd: string, span = 30): { start: string; end: string } {
  if (view === "list") return { start: ymd, end: addDays(ymd, span) };
  if (view === "day") return { start: ymd, end: addDays(ymd, 1) };
  if (view === "week") { const s = weekStart(ymd); return { start: s, end: addDays(s, 7) }; }
  if (view === "agenda") return { start: ymd, end: addDays(ymd, 30) };
  const s = weekStart(monthStart(ymd));
  return { start: s, end: addDays(s, 42) };
}

export function shift(view: CalendarView, ymd: string, dir: 1 | -1, span = 30): string {
  if (view === "list") return addDays(ymd, span * dir);
  if (view === "day") return addDays(ymd, dir);
  if (view === "week") return addDays(ymd, 7 * dir);
  if (view === "agenda") return addDays(ymd, 30 * dir);
  return addMonths(ymd, dir);
}

const fmt = (opts: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat(undefined, { ...opts, timeZone: "UTC" });

export function rangeTitle(view: CalendarView, ymd: string, span = 30): string {
  const d = toUtcDate(ymd);
  if (view === "month") return fmt({ month: "long", year: "numeric" }).format(d);
  if (view === "day") return fmt({ weekday: "long", day: "numeric", month: "long", year: "numeric" }).format(d);
  const { start, end } = viewRange(view, ymd, span);
  const a = toUtcDate(start);
  const b = toUtcDate(addDays(end, -1));
  const sameMonth = a.getUTCMonth() === b.getUTCMonth() && a.getUTCFullYear() === b.getUTCFullYear();
  return sameMonth ? `${a.getUTCDate()} – ${fmt({ day: "numeric", month: "short", year: "numeric" }).format(b)}`
    : `${fmt({ day: "numeric", month: "short" }).format(a)} – ${fmt({ day: "numeric", month: "short", year: "numeric" }).format(b)}`;
}

export function weekdayShort(ymd: string): string {
  return fmt({ weekday: "short" }).format(toUtcDate(ymd));
}

export function dayLabel(ymd: string): string {
  return fmt({ weekday: "long", day: "numeric", month: "long" }).format(toUtcDate(ymd));
}

/** "15:00" or "3:00 pm", following the browser's locale, for minutes since midnight. */
export function clockLabel(minutes: number): string {
  return fmt({ hour: "numeric", minute: "2-digit" }).format(new Date(Date.UTC(2000, 0, 1, Math.floor(minutes / 60), minutes % 60)));
}

export function hourLabel(hour: number): string {
  return fmt({ hour: "numeric" }).format(new Date(Date.UTC(2000, 0, 1, hour)));
}

// ---------------------------------------------------------------- event geometry
export function datePart(iso: string): string {
  return iso.slice(0, 10);
}

/** Minutes since midnight of the wall-clock time written in an ISO string ("2026-11-30T15:30+05:30" -> 930). */
export function minutesOf(iso: string): number {
  if (iso.length < 16) return 0;
  return Number(iso.slice(11, 13)) * 60 + Number(iso.slice(14, 16));
}

/** The days an event covers (all-day ends are exclusive; a timed event ending exactly at midnight does not cover the next day). */
export function eventDays(ev: CalendarEvent): string[] {
  const first = datePart(ev.start);
  let last = datePart(ev.end);
  if (ev.all_day) last = addDays(last, -1);
  else if (last > first && minutesOf(ev.end) === 0) last = addDays(last, -1);
  if (last < first) last = first;
  const out: string[] = [];
  for (let d = first; d <= last && out.length < 62; d = addDays(d, 1)) out.push(d);
  return out;
}

/** True for events drawn in the all-day row: all-day events and timed events spanning more than one day. */
export function isAllDayRow(ev: CalendarEvent): boolean {
  return ev.all_day || eventDays(ev).length > 1;
}

export function eventsOn(events: CalendarEvent[], ymd: string): CalendarEvent[] {
  return events.filter((e) => eventDays(e).includes(ymd));
}

export interface Placed { event: CalendarEvent; top: number; bottom: number; col: number; cols: number }

/**
 * Timed events of one day as boxes: `top`/`bottom` in minutes (at least 20 minutes tall so short events stay clickable). Overlapping events share
 * the width: each cluster of overlaps is split into as many columns as it needs, and every event takes the first free column.
 */
export function layoutDay(events: CalendarEvent[], ymd: string): Placed[] {
  const boxes = events
    .filter((e) => !isAllDayRow(e) && datePart(e.start) === ymd)
    .map((e) => {
      const top = minutesOf(e.start);
      const end = datePart(e.end) > ymd ? 24 * 60 : minutesOf(e.end);
      return { event: e, top, bottom: Math.min(24 * 60, Math.max(end, top + 20)), col: 0, cols: 1 };
    })
    .sort((a, b) => a.top - b.top || b.bottom - a.bottom);
  const out: Placed[] = [];
  let cluster: Placed[] = [];
  let clusterEnd = -1;
  const flush = () => {
    const cols = Math.max(1, ...cluster.map((p) => p.col + 1));
    cluster.forEach((p) => { p.cols = cols; });
    out.push(...cluster);
    cluster = [];
  };
  for (const box of boxes) {
    if (cluster.length && box.top >= clusterEnd) flush();
    const used = new Set(cluster.filter((p) => p.bottom > box.top).map((p) => p.col));
    let col = 0;
    while (used.has(col)) col += 1;
    box.col = col;
    cluster.push(box);
    clusterEnd = Math.max(clusterEnd, box.bottom);
  }
  if (cluster.length) flush();
  return out;
}

/** "HH:MM" input value for minutes since midnight. */
export function hm(minutes: number): string {
  const m = Math.max(0, Math.min(24 * 60 - 1, minutes));
  return `${pad(Math.floor(m / 60))}:${pad(m % 60)}`;
}

/** Text colour (charcoal or white) that reads on a given event colour. */
export function inkOn(hex: string): string {
  const v = hex.replace("#", "");
  if (v.length !== 6) return "#18181b";
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(v.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  const lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  return lum > 0.4 ? "#18181b" : "#ffffff";
}
