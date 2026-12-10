// Filters for calendar events. They run in the browser on the events already loaded for the period on screen, so they apply instantly to every
// view (day, week, month, agenda and the All events list). Hidden calendars are a separate, remembered choice (see the workspace).
import type { CalendarEvent } from "@/types/calendar";

export type EventKind = "any" | "timed" | "all_day";

export interface EventFilters {
  q: string;
  kind: EventKind;
  video: boolean; // has a Google Meet link
  guests: boolean; // has other guests
  needsReply: boolean; // I'm invited and haven't answered
  hideDeclined: boolean; // invitations I declined
  recurring: boolean; // repeating events only
  busyOnly: boolean; // hide events marked "free"
}

export const NO_FILTERS: EventFilters = { q: "", kind: "any", video: false, guests: false, needsReply: false, hideDeclined: false, recurring: false, busyOnly: false };

export const TOGGLES: { key: keyof Omit<EventFilters, "q" | "kind">; label: string }[] = [
  { key: "video", label: "Video call" },
  { key: "guests", label: "With guests" },
  { key: "needsReply", label: "Needs my reply" },
  { key: "hideDeclined", label: "Hide declined" },
  { key: "recurring", label: "Repeating" },
  { key: "busyOnly", label: "Busy only" },
];

/** My answer to an invitation, or null when I'm not a guest (my own events). */
export function myResponse(ev: CalendarEvent): string | null {
  const me = ev.attendees.find((a) => a.is_self);
  return me && !ev.organizer_self ? me.response : null;
}

function haystack(ev: CalendarEvent): string {
  return [ev.title, ev.location, ev.calendar_name, ev.organizer, (ev.description ?? "").replace(/<[^>]*>/g, " "),
          ...ev.attendees.flatMap((a) => [a.email, a.name])].filter(Boolean).join(" ").toLowerCase();
}

/** True when the event passes every active filter. Search words must all appear (title, place, description, calendar, organiser or guests). */
export function matchesFilters(ev: CalendarEvent, f: EventFilters): boolean {
  if (f.kind === "timed" && ev.all_day) return false;
  if (f.kind === "all_day" && !ev.all_day) return false;
  if (f.video && !ev.meet_link) return false;
  if (f.guests && !ev.attendees.some((a) => !a.is_self)) return false;
  const mine = myResponse(ev);
  if (f.needsReply && mine !== "needsAction") return false;
  if (f.hideDeclined && mine === "declined") return false;
  if (f.recurring && !ev.recurring) return false;
  if (f.busyOnly && !ev.busy) return false;
  const words = f.q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length) {
    const text = haystack(ev);
    if (!words.every((w) => text.includes(w))) return false;
  }
  return true;
}

export function activeFilterCount(f: EventFilters): number {
  return (f.q.trim() ? 1 : 0) + (f.kind !== "any" ? 1 : 0) + TOGGLES.filter((t) => f[t.key]).length;
}

const KEY = "lifeos.calendar.filters";
/** The remembered filters (not the search text, which is per visit). Storage may be unavailable: then nothing is remembered. */
export function readFilters(): EventFilters {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "{}") as Partial<EventFilters>;
    const out = { ...NO_FILTERS };
    if (saved.kind === "timed" || saved.kind === "all_day") out.kind = saved.kind;
    for (const t of TOGGLES) out[t.key] = saved[t.key] === true;
    return out;
  } catch {
    return { ...NO_FILTERS };
  }
}
export function writeFilters(f: EventFilters): void {
  try {
    const { q: _q, ...rest } = f; // eslint-disable-line @typescript-eslint/no-unused-vars
    localStorage.setItem(KEY, JSON.stringify(rest));
  } catch { /* not remembered */ }
}
