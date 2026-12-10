import { describe, expect, it } from "vitest";
import { NO_FILTERS, activeFilterCount, matchesFilters, myResponse } from "@/lib/calendar-filters";
import type { Attendee, CalendarEvent } from "@/types/calendar";

const me = (response: string): Attendee => ({ email: "me@example.com", name: null, response, organizer: false, is_self: true, optional: false });
const bob: Attendee = { email: "bob@example.com", name: "Bob Lee", response: "accepted", organizer: true, is_self: false, optional: false };
function ev(over: Partial<CalendarEvent> = {}): CalendarEvent {
  return { id: "e", calendar_id: "c", calendar_name: "Work", title: "Design review", description: "<p>Budget <b>Q3</b></p>", location: "Room 4", all_day: false,
           start: "2099-03-10T10:00+05:30", end: "2099-03-10T11:00+05:30", status: "confirmed", attendees: [], organizer: "me@example.com", organizer_self: true,
           html_link: null, meet_link: null, reminders_default: true, reminders: [], recurring: false, color: "#039be5", busy: true, editable: true, when: "", ...over };
}
const f = (over: object) => ({ ...NO_FILTERS, ...over });

describe("calendar filters", () => {
  it("matches every search word across title, place, description, calendar and guests", () => {
    const e = ev({ attendees: [bob] });
    expect(matchesFilters(e, f({ q: "design room" }))).toBe(true);
    expect(matchesFilters(e, f({ q: "q3" }))).toBe(true); // description text, tags ignored
    expect(matchesFilters(e, f({ q: "bob work" }))).toBe(true);
    expect(matchesFilters(e, f({ q: "design zebra" }))).toBe(false);
    expect(matchesFilters(e, f({ q: "<b>" }))).toBe(false);
  });

  it("filters by type and by the quick toggles", () => {
    expect(matchesFilters(ev({ all_day: true }), f({ kind: "timed" }))).toBe(false);
    expect(matchesFilters(ev(), f({ kind: "all_day" }))).toBe(false);
    expect(matchesFilters(ev(), f({ video: true }))).toBe(false);
    expect(matchesFilters(ev({ meet_link: "https://meet.google.com/x" }), f({ video: true }))).toBe(true);
    expect(matchesFilters(ev({ attendees: [me("accepted")] }), f({ guests: true }))).toBe(false); // only me
    expect(matchesFilters(ev({ attendees: [me("accepted"), bob] }), f({ guests: true }))).toBe(true);
    expect(matchesFilters(ev({ busy: false }), f({ busyOnly: true }))).toBe(false);
    expect(matchesFilters(ev({ recurring: true }), f({ recurring: true }))).toBe(true);
  });

  it("knows my reply to invitations (never for my own events)", () => {
    const invite = (r: string) => ev({ organizer: "bob@example.com", organizer_self: false, attendees: [me(r), bob] });
    expect(myResponse(invite("needsAction"))).toBe("needsAction");
    expect(myResponse(ev({ attendees: [me("accepted")] }))).toBeNull();
    expect(matchesFilters(invite("needsAction"), f({ needsReply: true }))).toBe(true);
    expect(matchesFilters(invite("accepted"), f({ needsReply: true }))).toBe(false);
    expect(matchesFilters(invite("declined"), f({ hideDeclined: true }))).toBe(false);
    expect(matchesFilters(ev(), f({ hideDeclined: true }))).toBe(true);
  });

  it("counts active filters", () => {
    expect(activeFilterCount(NO_FILTERS)).toBe(0);
    expect(activeFilterCount(f({ q: " x ", kind: "timed", video: true }))).toBe(3);
  });
});
