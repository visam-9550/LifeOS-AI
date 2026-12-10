export type Priority = "low" | "medium" | "high";

export interface Subtask {
  id: string;
  title: string;
  done: boolean;
}

export interface Task {
  id: string;
  title: string;
  description: string | null;
  status: "open" | "done";
  priority: Priority;
  due: string | null;
  due_at: string | null;
  due_date_only: boolean;
  overdue: boolean;
  plan: string | null;
  estimate_minutes: number | null;
  list_name: string | null;
  subtasks: Subtask[];
  scheduled: string | null;
  scheduled_start: string | null;
  scheduled_end: string | null;
  completed_at: string | null;
  created_at: string | null;
}

export interface TaskInput {
  title: string;
  description?: string | null;
  due_date?: string | null;
  priority?: Priority;
  estimate_minutes?: number | null;
  list_name?: string | null;
  subtasks?: string[];
}

export interface TaskPatch extends Partial<Omit<TaskInput, "subtasks">> {
  clear_due?: boolean;
}

export interface Reminder {
  id: string;
  message: string;
  frequency: "once" | "daily" | "weekly" | "monthly";
  schedule: string;
  next_run: string | null;
  next_run_at: string | null;
  status: "active" | "cancelled" | "completed";
  notice: string | null;
}

export interface ReminderInput {
  message: string;
  frequency: Reminder["frequency"];
  remind_at?: string | null;
  at_time?: string | null;
  day?: string | null;
}

export interface PlanBlock {
  kind: "task" | "event" | "fixed";
  start: string;
  end: string;
  time: string;
  title: string;
  task_id: string | null;
  reason: string | null;
}

export interface DayPlan {
  date: string;
  day_label: string;
  window: string;
  blocks: PlanBlock[];
  unscheduled: { task_id: string; title: string; minutes: number; reason: string }[];
  deferred: number;
  planned_minutes: number;
  free_minutes: number;
  calendar_checked: boolean;
  notes: string[];
  created_at: string | null;
}

export interface Overview {
  date: string;
  day_label: string;
  overdue: number;
  due_today: number;
  done_today: number;
  done_this_week: number;
  open_total: number;
  focus: Task[];
  next_reminders: Reminder[];
  plan: DayPlan | null;
}
