import { describe, expect, it } from "vitest";
import { addDays, addMonths, eventDays, isAllDayRow, layoutDay, minutesOf, nowMinutesIn, rangeTitle, shift, todayIn, viewRange, weekStart } from "@/lib/calendar-dates";
import type { CalendarEvent } from "@/types/calendar";

function ev(id: string, start: string, end: string, extra: Partial<CalendarEvent> = {}): CalendarEvent {
  return { id, calendar_id: "c", calendar_name: "Me", title: id, description: null, location: null, all_day: start.length === 10, start, end, status: "confirmed",
           attendees: [], organizer: null, organizer_self: true, html_link: null, meet_link: null, reminders_default: true, reminders: [], recurring: false,
           color: "#039be5", busy: true, editable: true, when: "", ...extra };
}

describe("calendar dates", () => {
  it("does date arithmetic without daylight-saving surprises", () => {
    expect(addDays("2026-03-28", 2)).toBe("2026-03-30");
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addMonths("2026-01-31", 1)).toBe("2026-02-28");
    expect(weekStart("2026-11-29")).toBe("2026-11-23"); // Sunday -> Monday before
    expect(weekStart("2026-11-23")).toBe("2026-11-23");
  });

  it("works out each view's range and navigation", () => {
    expect(viewRange("day", "2026-11-28")).toEqual({ start: "2026-11-28", end: "2026-11-29" });
    expect(viewRange("week", "2026-11-28")).toEqual({ start: "2026-11-23", end: "2026-11-30" });
    expect(viewRange("month", "2026-11-28")).toEqual({ start: "2026-10-26", end: "2026-12-07" });
    expect(shift("month", "2026-11-28", 1)).toBe("2026-12-28");
    expect(shift("week", "2026-11-28", -1)).toBe("2026-11-21");
    expect(rangeTitle("week", "2026-11-28")).toMatch(/23.*29.*2026/);
  });

  it("reads today and the time in the profile timezone, not the browser's", () => {
    const instant = new Date("2026-11-28T20:00:00Z");
    expect(todayIn("Asia/Kolkata", instant)).toBe("2026-11-29");
    expect(todayIn("America/New_York", instant)).toBe("2026-11-28");
    expect(nowMinutesIn("Asia/Kolkata", instant)).toBe(1 * 60 + 30);
  });

  it("knows which days an event covers", () => {
    expect(minutesOf("2026-11-30T15:30+05:30")).toBe(930);
    expect(eventDays(ev("a", "2026-11-30", "2026-12-02"))).toEqual(["2026-11-30", "2026-12-01"]); // all-day end is exclusive
    expect(eventDays(ev("b", "2026-11-30T22:00+05:30", "2026-12-01T00:00+05:30"))).toEqual(["2026-11-30"]); // ends at midnight
    expect(isAllDayRow(ev("c", "2026-11-30T22:00+05:30", "2026-12-01T02:00+05:30"))).toBe(true);
  });

  it("places overlapping events side by side", () => {
    const placed = layoutDay([
      ev("a", "2026-11-30T09:00+05:30", "2026-11-30T10:00+05:30"),
      ev("b", "2026-11-30T09:30+05:30", "2026-11-30T10:30+05:30"),
      ev("c", "2026-11-30T11:00+05:30", "2026-11-30T11:10+05:30"),
    ], "2026-11-30");
    const by = Object.fromEntries(placed.map((p) => [p.event.id, p]));
    expect([by.a.col, by.a.cols, by.b.col, by.b.cols]).toEqual([0, 2, 1, 2]);
    expect([by.c.col, by.c.cols, by.c.bottom - by.c.top]).toEqual([0, 1, 20]); // short events stay clickable
  });
});
