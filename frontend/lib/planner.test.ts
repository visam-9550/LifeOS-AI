import { describe, expect, it } from "vitest";
import { dueValue, groupTasks, localParts, minutesLabel, parseMinutes, stepProgress } from "@/lib/planner";
import type { Task } from "@/types/planner";

const task = (over: Partial<Task>): Task => ({
  id: "t", title: "Task", description: null, status: "open", priority: "medium", due: null, due_at: null, due_date_only: false, overdue: false, plan: null,
  estimate_minutes: null, list_name: null, subtasks: [], scheduled: null, scheduled_start: null, scheduled_end: null, completed_at: null, created_at: null, ...over,
});

describe("planner helpers", () => {
  it("reads instants in the user's timezone", () => {
    expect(localParts("2026-12-01T20:00:00Z", "Asia/Kolkata")).toEqual({ date: "2026-12-02", time: "01:30" });
  });

  it("groups tasks into overdue, today, upcoming, no date and done, in a useful order", () => {
    const tz = "UTC";
    const groups = groupTasks([
      task({ id: "a", title: "Later", due_at: "2026-12-05T09:00:00Z" }),
      task({ id: "b", title: "Late", due_at: "2026-11-30T09:00:00Z", overdue: true }),
      task({ id: "c", title: "Today low", due_at: "2026-12-01T09:00:00Z", priority: "low" }),
      task({ id: "d", title: "Today early", due_at: "2026-12-01T08:00:00Z" }),
      task({ id: "e", title: "Someday high", priority: "high" }),
      task({ id: "f", title: "Someday low", priority: "low" }),
      task({ id: "g", title: "Finished", status: "done", completed_at: "2026-12-01T10:00:00Z" }),
    ], "2026-12-01", tz);
    expect(groups.map((g) => [g.key, g.items.map((t) => t.id)])).toEqual([
      ["overdue", ["b"]], ["today", ["d", "c"]], ["upcoming", ["a"]], ["someday", ["e", "f"]], ["done", ["g"]],
    ]);
  });

  it("builds due values and reads estimates", () => {
    expect(dueValue("2026-12-01", "")).toBe("2026-12-01");
    expect(dueValue("2026-12-01", "15:30")).toBe("2026-12-01T15:30");
    expect(dueValue("", "15:30")).toBeNull();
    expect([parseMinutes("45"), parseMinutes("1h"), parseMinutes("1h 30m"), parseMinutes("90 min"), parseMinutes("1.5h"), parseMinutes("soon"), parseMinutes("")])
      .toEqual([45, 60, 90, 90, 90, null, null]);
    expect([minutesLabel(45), minutesLabel(60), minutesLabel(95), minutesLabel(null)]).toEqual(["45 min", "1h", "1h 35m", ""]);
  });

  it("shows step progress only when there are steps", () => {
    expect(stepProgress(task({}))).toBeNull();
    expect(stepProgress(task({ subtasks: [{ id: "1", title: "a", done: true }, { id: "2", title: "b", done: false }] }))).toBe("1/2");
  });
});
