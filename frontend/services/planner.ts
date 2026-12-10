import { apiJson } from "@/services/api-client";
import type { DayPlan, Overview, Reminder, ReminderInput, Task, TaskInput, TaskPatch } from "@/types/planner";

/** A reminder occurrence or a dated task, in the user's timezone (what the calendar shows as "LifeOS reminders & tasks"). */
export interface AgendaItem {
  kind: "reminder" | "task";
  id: string;
  title: string;
  start: string;
  end: string;
  all_day: boolean;
  status: string;
  frequency: string | null;
  priority: string | null;
}

export function getAgenda(start: string, end: string, signal?: AbortSignal): Promise<{ items: AgendaItem[]; time_zone: string }> {
  return apiJson(`/planner/agenda`, { query: { start, end }, signal });
}
/** "Add my reminders to Google Calendar": on adds every active reminder there, off removes the events LifeOS added. */
export function setReminderCalendarSync(enabled: boolean): Promise<{ enabled: boolean; synced: number; note: string | null }> {
  return apiJson(`/reminders/calendar-sync`, { method: "POST", body: { enabled } });
}

// ---------------------------------------------------------------- tasks
export function listTasks(opts: { status?: "open" | "done" | "all"; list?: string; q?: string; limit?: number } = {}, signal?: AbortSignal):
  Promise<{ items: Task[]; total: number }> {
  return apiJson(`/tasks`, { query: { status: opts.status ?? "open", list: opts.list || undefined, q: opts.q || undefined, limit: opts.limit ?? 200 }, signal });
}
export function listTaskLists(signal?: AbortSignal): Promise<{ items: string[] }> {
  return apiJson(`/task-lists`, { signal });
}
export function createTask(body: TaskInput): Promise<Task> {
  return apiJson(`/tasks`, { method: "POST", body });
}
export function updateTask(id: string, patch: TaskPatch): Promise<Task> {
  return apiJson(`/tasks/${id}`, { method: "PATCH", body: patch });
}
export function completeTask(id: string): Promise<Task> {
  return apiJson(`/tasks/${id}/complete`, { method: "POST" });
}
export function reopenTask(id: string): Promise<Task> {
  return apiJson(`/tasks/${id}/reopen`, { method: "POST" });
}
export function deleteTask(id: string): Promise<void> {
  return apiJson(`/tasks/${id}`, { method: "DELETE" });
}
export function addSubtask(id: string, title: string): Promise<Task> {
  return apiJson(`/tasks/${id}/subtasks`, { method: "POST", body: { title } });
}
export function updateSubtask(id: string, stepId: string, patch: { title?: string; done?: boolean }): Promise<Task> {
  return apiJson(`/tasks/${id}/subtasks/${stepId}`, { method: "PATCH", body: patch });
}
export function deleteSubtask(id: string, stepId: string): Promise<Task> {
  return apiJson(`/tasks/${id}/subtasks/${stepId}`, { method: "DELETE" });
}
/** AI-suggested checklist steps (added to the task's existing steps). */
export function breakDownTask(id: string, steps = 5): Promise<Task> {
  return apiJson(`/tasks/${id}/break-down`, { method: "POST", body: { steps } });
}
export function rescheduleTasks(which: "overdue" | "today", toDate: string): Promise<{ moved: Task[]; to: string }> {
  return apiJson(`/tasks/reschedule`, { method: "POST", body: { which, to_date: toDate } });
}

// ---------------------------------------------------------------- day plan and overview
export function planDay(body: { date?: string; start_time?: string; end_time?: string }): Promise<DayPlan> {
  return apiJson(`/planner/day-plan`, { method: "POST", body });
}
/** The saved plan for a day, or null when there is none yet. */
export async function getDayPlan(date: string, signal?: AbortSignal): Promise<DayPlan | null> {
  try {
    return await apiJson<DayPlan>(`/planner/day-plan`, { query: { date }, signal });
  } catch (e) {
    if (e && typeof e === "object" && "status" in e && (e as { status: number }).status === 404) return null;
    throw e;
  }
}
export function getOverview(signal?: AbortSignal): Promise<Overview> {
  return apiJson(`/planner/overview`, { signal });
}

// ---------------------------------------------------------------- reminders
export function listReminders(status: "active" | "cancelled" | "all" = "active", signal?: AbortSignal): Promise<{ items: Reminder[]; total: number }> {
  return apiJson(`/reminders`, { query: { status, limit: 50 }, signal });
}
export function createReminder(body: ReminderInput): Promise<Reminder> {
  return apiJson(`/reminders`, { method: "POST", body });
}
export function cancelReminder(id: string): Promise<Reminder> {
  return apiJson(`/reminders/${id}/cancel`, { method: "POST" });
}
export function deleteReminder(id: string): Promise<void> {
  return apiJson(`/reminders/${id}`, { method: "DELETE" });
}
