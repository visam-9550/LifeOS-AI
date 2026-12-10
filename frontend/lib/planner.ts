/** Pure helpers for the Planner page: grouping tasks, local dates/times in the user's timezone, and short labels. */
import type { Task } from "@/types/planner";

export type GroupKey = "overdue" | "today" | "upcoming" | "someday" | "done";
export const GROUP_LABEL: Record<GroupKey, string> = {
  overdue: "Overdue", today: "Today", upcoming: "Upcoming", someday: "No date", done: "Done",
};
const PRIORITY_RANK = { high: 0, medium: 1, low: 2 } as const;

/** { date: "2026-12-01", time: "15:30" } for an instant, in `timeZone`. */
export function localParts(iso: string, timeZone: string): { date: string; time: string } {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
    .formatToParts(new Date(iso));
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  return { date: `${get("year")}-${get("month")}-${get("day")}`, time: `${get("hour")}:${get("minute")}` };
}

export function groupOf(task: Task, today: string, timeZone: string): GroupKey {
  if (task.status === "done") return "done";
  if (!task.due_at) return "someday";
  if (task.overdue) return "overdue";
  const { date } = localParts(task.due_at, timeZone);
  if (date < today) return "overdue";
  return date === today ? "today" : "upcoming";
}

/** Tasks in display groups (empty groups left out), each sorted: due time, then priority, then title. Done: most recently finished first. */
export function groupTasks(tasks: Task[], today: string, timeZone: string): { key: GroupKey; items: Task[] }[] {
  const order: GroupKey[] = ["overdue", "today", "upcoming", "someday", "done"];
  const buckets = new Map<GroupKey, Task[]>(order.map((k) => [k, []]));
  for (const t of tasks) buckets.get(groupOf(t, today, timeZone))!.push(t);
  const byDue = (a: Task, b: Task) =>
    (a.due_at ?? "9999").localeCompare(b.due_at ?? "9999") || PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority] || a.title.localeCompare(b.title);
  return order
    .map((key) => ({
      key,
      items: [...buckets.get(key)!].sort(key === "done" ? (a, b) => (b.completed_at ?? "").localeCompare(a.completed_at ?? "")
        : key === "someday" ? (a, b) => PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority] || a.title.localeCompare(b.title) : byDue),
    }))
    .filter((g) => g.items.length > 0);
}

/** The value the API expects for a due date: "2026-12-01" or "2026-12-01T15:30". */
export function dueValue(date: string, time: string): string | null {
  if (!date) return null;
  return time ? `${date}T${time}` : date;
}

export function minutesLabel(m: number | null | undefined): string {
  if (!m) return "";
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  const rest = m % 60;
  return rest ? `${h}h ${rest}m` : `${h}h`;
}

/** "45", "1h", "1h 30m", "90 min", "1.5h" -> minutes (null when empty or unreadable). */
export function parseMinutes(text: string): number | null {
  const t = text.trim().toLowerCase();
  if (!t) return null;
  if (/^\d+$/.test(t)) return Number(t);
  const h = t.match(/(\d+(?:\.\d+)?)\s*h/);
  const m = t.match(/(\d+)\s*m/);
  if (!h && !m) return null;
  return Math.round((h ? Number(h[1]) * 60 : 0) + (m ? Number(m[1]) : 0));
}

export function stepProgress(task: Task): string | null {
  if (!task.subtasks.length) return null;
  return `${task.subtasks.filter((s) => s.done).length}/${task.subtasks.length}`;
}
