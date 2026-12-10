import { describe, expect, it } from "vitest";
import { agendaToEvent, LIFEOS_CALENDAR_ID } from "@/lib/calendar-lifeos";

describe("LifeOS reminders and tasks on the calendar", () => {
  it("turns a reminder occurrence into a view-only event", () => {
    const ev = agendaToEvent({ kind: "reminder", id: "r1", title: "Team standup", start: "2099-03-09T09:30+05:30", end: "2099-03-09T09:45+05:30", all_day: false, status: "active", frequency: "weekly", priority: null });
    expect(ev).toMatchObject({ calendar_id: LIFEOS_CALENDAR_ID, title: "Team standup", editable: false, recurring: true });
    expect(ev.description).toMatch(/repeats every week/);
    expect(ev.id).toBe("reminder:r1:2099-03-09T09:30+05:30"); // each occurrence is its own item
  });

  it("shows dated tasks all day and marks done ones", () => {
    const ev = agendaToEvent({ kind: "task", id: "t1", title: "File taxes", start: "2099-03-12", end: "2099-03-13", all_day: true, status: "done", frequency: null, priority: "high" });
    expect(ev).toMatchObject({ all_day: true, title: "✓ File taxes" });
    expect(ev.description).toBe("Task · high priority · done");
  });
});
