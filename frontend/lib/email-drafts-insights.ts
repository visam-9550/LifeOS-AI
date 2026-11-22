import type { DayCount } from "@/types/email-drafts";

export interface Point { key: string; label: string; value: number }

const WEEK = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];

/** Server counts in week order (Monday first). Values are shown as given. */
export function weekdayPoints(byWeekday: Record<string, number>): Point[] {
  const rank = (k: string) => { const i = WEEK.indexOf(k.toLowerCase()); return i < 0 ? 99 : i; };
  return Object.entries(byWeekday).sort((a, b) => rank(a[0]) - rank(b[0])).map(([k, v]) => ({ key: k, label: k.slice(0, 3), value: v }));
}

/** by_day rows are `{date, count}`; tolerate a few alternative key names rather than showing nothing. */
export function dayPoints(rows: DayCount[]): Point[] {
  return rows.flatMap((r) => {
    const key = String(r.date ?? r.day ?? "");
    const value = Number(r.count ?? r.messages ?? 0);
    return key ? [{ key, label: key.slice(5), value: Number.isFinite(value) ? value : 0 }] : [];
  });
}

/** Rounds a maximum up to a tidy axis ceiling (1, 2, 5, 10, 20, 50...). */
export function niceCeiling(max: number): number {
  if (max <= 4) return Math.max(max, 1);
  const pow = 10 ** Math.floor(Math.log10(max));
  const n = max / pow;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * pow;
}

export function sortedEntries(counts: Record<string, number>): [string, number][] {
  return Object.entries(counts).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}

export function humanize(key: string): string {
  const s = key.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}
