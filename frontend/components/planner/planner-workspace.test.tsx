import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PlannerWorkspace } from "@/components/planner/planner-workspace";
import {
  breakDownTask, completeTask, createReminder, createTask, getDayPlan, getOverview, listReminders, listTaskLists, listTasks, planDay, rescheduleTasks,
} from "@/services/planner";
import { useAuthStore } from "@/stores/auth-store";
import type { DayPlan, Overview, Task } from "@/types/planner";

globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;

const replace = vi.fn();
let search = new URLSearchParams();
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace, push: vi.fn() }), useSearchParams: () => search }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock("next-themes", () => ({ useTheme: () => ({ setTheme: vi.fn() }) }));
vi.mock("@/services/planner", () => ({
  listTasks: vi.fn(), listTaskLists: vi.fn(), createTask: vi.fn(), updateTask: vi.fn(), completeTask: vi.fn(), reopenTask: vi.fn(), deleteTask: vi.fn(),
  addSubtask: vi.fn(), updateSubtask: vi.fn(), deleteSubtask: vi.fn(), breakDownTask: vi.fn(), rescheduleTasks: vi.fn(), planDay: vi.fn(), getDayPlan: vi.fn(),
  getOverview: vi.fn(), listReminders: vi.fn(), createReminder: vi.fn(), cancelReminder: vi.fn(), deleteReminder: vi.fn(),
}));

const task = (over: Partial<Task> = {}): Task => ({
  id: "t1", title: "Write report", description: null, status: "open", priority: "high", due: "Tue 01 Dec 2026", due_at: "2099-01-01T18:29:00Z", due_date_only: true,
  overdue: false, plan: null, estimate_minutes: 90, list_name: "Work", subtasks: [], scheduled: null, scheduled_start: null, scheduled_end: null, completed_at: null,
  created_at: "2026-11-30T10:00:00Z", ...over,
});
const plan: DayPlan = {
  date: "2099-01-01", day_label: "Thursday 01 January 2099", window: "09:00-18:00", deferred: 0, planned_minutes: 90, free_minutes: 300, calendar_checked: true,
  notes: ["Google Calendar wasn't checked"], created_at: null, unscheduled: [{ task_id: "t9", title: "Huge task", minutes: 600, reason: "needs 600 min but the longest free slot left is 300 min" }],
  blocks: [
    { kind: "event", start: "", end: "", time: "11:00-12:00", title: "Design review", task_id: null, reason: null },
    { kind: "task", start: "", end: "", time: "12:05-13:35", title: "Write report", task_id: "t1", reason: "due today" },
  ],
};
const overview: Overview = {
  date: "2099-01-01", day_label: "Thursday 01 January", overdue: 2, due_today: 1, done_today: 3, done_this_week: 7, open_total: 9, focus: [task()], next_reminders: [], plan: null,
};

beforeEach(() => {
  vi.clearAllMocks();
  search = new URLSearchParams();
  useAuthStore.setState({ user: { id: "u", full_name: "Ada", email: "a@example.com", is_active: true, is_verified: true,
    preferences: { theme: "light", show_confidence: false, expand_analysis: false, timezone: "UTC", planner_day_start: "09:00", planner_day_end: "18:00" } } } as never);
  vi.mocked(getOverview).mockResolvedValue(overview);
  vi.mocked(getDayPlan).mockResolvedValue(null);
  vi.mocked(listTasks).mockResolvedValue({ items: [task()], total: 1 });
  vi.mocked(listTaskLists).mockResolvedValue({ items: ["Home", "Work"] });
  vi.mocked(listReminders).mockResolvedValue({ items: [], total: 0 });
});

describe("PlannerWorkspace", () => {
  it("shows today's numbers and plans the day with the chosen hours", async () => {
    vi.mocked(planDay).mockResolvedValue(plan);
    const user = userEvent.setup();
    render(<PlannerWorkspace />);
    expect(await screen.findByText("Overdue")).toBeInTheDocument();
    expect(screen.getByText("No plan for this day yet. Press “Plan my day”.")).toBeInTheDocument();
    vi.mocked(getDayPlan).mockResolvedValue(plan);
    await user.click(screen.getByRole("button", { name: "Plan my day" }));
    expect(planDay).toHaveBeenCalledWith({ date: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/), start_time: "09:00", end_time: "18:00" });
    const timeline = await screen.findByRole("list", { name: /Plan for/ });
    expect(within(timeline).getByText("Design review")).toBeInTheDocument();
    expect(within(timeline).getByText("Meeting")).toBeInTheDocument();
    expect(within(timeline).getByText("due today")).toBeInTheDocument();
    expect(screen.getByText(/Huge task/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Re-plan" })).toBeInTheDocument();
  });

  it("completes a focus task with its checkbox", async () => {
    vi.mocked(completeTask).mockResolvedValue(task({ status: "done" }));
    const user = userEvent.setup();
    render(<PlannerWorkspace />);
    await user.click(await screen.findByRole("checkbox", { name: "Mark “Write report” as done" }));
    expect(completeTask).toHaveBeenCalledWith("t1");
  });

  it("lists tasks by group, quick-adds into the chosen list and moves overdue tasks", async () => {
    search = new URLSearchParams("tab=tasks");
    vi.mocked(listTasks).mockResolvedValue({ items: [task(), task({ id: "t2", title: "Pay rent", overdue: true, priority: "medium", list_name: null })], total: 2 });
    vi.mocked(createTask).mockResolvedValue(task({ id: "t3", title: "Buy paint" }));
    vi.mocked(rescheduleTasks).mockResolvedValue({ moved: [], to: "2099-01-02" });
    const user = userEvent.setup();
    render(<PlannerWorkspace />);
    expect(await screen.findByRole("heading", { name: /Overdue/ })).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("List"), "Home");
    await user.type(screen.getByLabelText("Quick add task"), "Buy paint{Enter}");
    expect(createTask).toHaveBeenCalledWith({ title: "Buy paint", list_name: "Home" });
    vi.mocked(listTasks).mockResolvedValue({ items: [task({ id: "t2", title: "Pay rent", overdue: true })], total: 1 });
    await user.selectOptions(screen.getByLabelText("List"), "");
    await user.click(await screen.findByRole("button", { name: /Move 1 overdue to tomorrow/ }));
    expect(rescheduleTasks).toHaveBeenCalledWith("overdue", expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/));
  });

  it("creates a detailed task with an estimate and steps", async () => {
    search = new URLSearchParams("tab=tasks");
    vi.mocked(createTask).mockResolvedValue(task());
    const user = userEvent.setup();
    render(<PlannerWorkspace />);
    await user.click(await screen.findByRole("button", { name: "New task" }));
    await user.type(screen.getByLabelText("Title"), "Prepare board deck");
    await user.type(screen.getByLabelText("Due date"), "2099-01-05");
    await user.type(screen.getByLabelText("Estimate"), "1h 30m");
    await user.type(screen.getByLabelText("New step"), "Collect numbers{Enter}");
    await user.click(screen.getByRole("button", { name: "Add task" }));
    expect(createTask).toHaveBeenCalledWith({ title: "Prepare board deck", description: null, priority: "medium", estimate_minutes: 90, list_name: null,
                                              due_date: "2099-01-05", subtasks: ["Collect numbers"] });
  });

  it("asks AI for steps on an existing task", async () => {
    search = new URLSearchParams("tab=tasks");
    vi.mocked(breakDownTask).mockResolvedValue(task({ subtasks: [{ id: "s1", title: "Outline the sections", done: false }] }));
    const user = userEvent.setup();
    render(<PlannerWorkspace />);
    await user.click(await screen.findByRole("button", { name: /Write report/ }));
    await user.click(screen.getByRole("button", { name: /Suggest steps/ }));
    expect(breakDownTask).toHaveBeenCalledWith("t1");
    expect(await screen.findByText("Outline the sections")).toBeInTheDocument();
  });

  it("sets a weekly reminder", async () => {
    search = new URLSearchParams("tab=reminders");
    vi.mocked(createReminder).mockResolvedValue({ id: "r", message: "review goals", frequency: "weekly", schedule: "Every Monday at 09:00 (UTC)", next_run: null,
      next_run_at: null, status: "active", notice: null });
    const user = userEvent.setup();
    render(<PlannerWorkspace />);
    await user.type(await screen.findByLabelText("Remind me to"), "review goals");
    await user.selectOptions(screen.getByLabelText("Repeat"), "weekly");
    await user.selectOptions(screen.getByLabelText("On"), "friday");
    await user.click(screen.getByRole("button", { name: "Set" }));
    expect(createReminder).toHaveBeenCalledWith({ message: "review goals", frequency: "weekly", at_time: "09:00", day: "friday" });
  });
});
