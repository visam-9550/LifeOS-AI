import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CalendarWorkspace } from "@/components/calendar/calendar-workspace";
import { authorizeCalendar, createEvent, deleteEvent, getCalendarStatus, listEvents } from "@/services/calendar";
import type { CalendarEvent, CalendarStatus, EventList } from "@/types/calendar";

// Radix Switch measures itself; jsdom has no ResizeObserver.
globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;

const replace = vi.fn();
let search = new URLSearchParams("view=week&date=2099-03-10");
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace, push: vi.fn() }), useSearchParams: () => search }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock("@/services/calendar", () => ({
  getCalendarStatus: vi.fn(), authorizeCalendar: vi.fn(), disconnectCalendar: vi.fn(), listEvents: vi.fn(), createEvent: vi.fn(), updateEvent: vi.fn(), deleteEvent: vi.fn(),
}));

const connected: CalendarStatus = { configured: true, connected: true, account: "me@example.com", access: "read_write", needs_reauth: false, google_accounts: ["me@example.com"], time_zone: "Asia/Kolkata" };
const event = (over: Partial<CalendarEvent> = {}): CalendarEvent => ({
  id: "e1", calendar_id: "me@example.com", calendar_name: "me@example.com", title: "Design review", description: "<p>Agenda</p>", location: "Room 4", all_day: false,
  start: "2099-03-10T15:00+05:30", end: "2099-03-10T16:00+05:30", status: "confirmed", attendees: [{ email: "bob@example.com", name: "Bob", response: "accepted", organizer: false, is_self: false, optional: false }],
  organizer: "me@example.com", organizer_self: true, html_link: "https://calendar.google.com/x", meet_link: null, reminders_default: true, reminders: [], recurring: false,
  color: "#039be5", busy: true, editable: true, when: "Tue 10 Mar 2099, 15:00–16:00", ...over,
});
const list = (items: CalendarEvent[]): EventList => ({
  items, start: "2099-03-09T00:00+05:30", end: "2099-03-16T00:00+05:30", time_zone: "Asia/Kolkata", truncated: false,
  calendars: [{ id: "me@example.com", name: "me@example.com", primary: true, color: "#039be5", access_role: "owner", writable: true, time_zone: "Asia/Kolkata", selected: true }],
});

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  search = new URLSearchParams("view=week&date=2099-03-10");
  vi.mocked(getCalendarStatus).mockResolvedValue(connected);
  vi.mocked(listEvents).mockResolvedValue(list([event(), event({ id: "h", title: "Holi", all_day: true, start: "2099-03-10", end: "2099-03-11", editable: false, attendees: [] })]));
});

describe("CalendarWorkspace", () => {
  it("offers to connect when Calendar is not connected, adding it to the Google account already used for email", async () => {
    vi.mocked(getCalendarStatus).mockResolvedValue({ ...connected, connected: false, account: null, access: "none" });
    vi.mocked(authorizeCalendar).mockResolvedValue({ authorization_url: "https://accounts.google.com/x" });
    const assign = vi.fn();
    Object.defineProperty(window, "location", { value: { ...window.location, assign }, writable: true });
    const user = userEvent.setup();
    render(<CalendarWorkspace />);
    expect(await screen.findByRole("heading", { name: "Connect Google Calendar" })).toBeInTheDocument();
    expect(screen.getByText("me@example.com")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /View and edit events/ }));
    expect(authorizeCalendar).toHaveBeenCalledWith("read_write", "me@example.com");
    expect(assign).toHaveBeenCalledWith("https://accounts.google.com/x");
  });

  it("loads the week shown in the URL and draws timed and all-day events", async () => {
    render(<CalendarWorkspace />);
    expect(await screen.findByRole("button", { name: /Design review/ })).toBeInTheDocument();
    expect(listEvents).toHaveBeenCalledWith("2099-03-09", "2099-03-16", {}, expect.anything());
    expect(screen.getByRole("button", { name: /Holi/ })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Week" })).toHaveAttribute("aria-selected", "true");
  });

  it("switches views and moves through time with the URL", async () => {
    const user = userEvent.setup();
    render(<CalendarWorkspace />);
    await screen.findByRole("button", { name: /Design review/ });
    await user.click(screen.getByRole("tab", { name: "Month" }));
    expect(replace).toHaveBeenLastCalledWith("/calendar?view=month&date=2099-03-10", { scroll: false });
    await user.click(screen.getByRole("button", { name: "Next week" }));
    expect(replace).toHaveBeenLastCalledWith("/calendar?view=week&date=2099-03-17", { scroll: false });
  });

  it("shows an event's details as plain text and deletes it after confirming", async () => {
    vi.mocked(deleteEvent).mockResolvedValue({ id: "e1", title: "Design review", when: "", notified: true });
    const user = userEvent.setup();
    render(<CalendarWorkspace />);
    await user.click(await screen.findByRole("button", { name: /Design review/ }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Room 4")).toBeInTheDocument();
    expect(within(dialog).getByText("Agenda")).toBeInTheDocument(); // HTML description shown as text
    expect(within(dialog).getByText("Going")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Delete" }));
    await user.click(within(dialog).getByRole("button", { name: "Delete event" }));
    expect(deleteEvent).toHaveBeenCalledWith("me@example.com", "e1", true);
  });

  it("creates an event with an idempotency key and validates the form", async () => {
    vi.mocked(createEvent).mockImplementation(async (body) => event({ id: "new", title: body.title }));
    const user = userEvent.setup();
    render(<CalendarWorkspace />);
    await screen.findByRole("button", { name: /Design review/ });
    await user.click(screen.getByRole("button", { name: "New event" }));
    const dialog = await screen.findByRole("dialog");
    const save = within(dialog).getByRole("button", { name: "Create event" });
    expect(save).toBeDisabled(); // a title is required
    await user.type(within(dialog).getByLabelText("Title"), "Gym");
    await user.type(within(dialog).getByLabelText(/Guests/), "not-an-email");
    expect(within(dialog).getByText(/is not an email address/)).toBeInTheDocument();
    await user.clear(within(dialog).getByLabelText(/Guests/));
    await user.click(save);
    expect(createEvent).toHaveBeenCalledWith(expect.objectContaining({ title: "Gym", start: "2099-03-10T09:00", end: "2099-03-10T10:00", calendar: "me@example.com" }), expect.any(String));
  });

  it("is view-only when Calendar was connected read-only", async () => {
    vi.mocked(getCalendarStatus).mockResolvedValue({ ...connected, access: "read" });
    render(<CalendarWorkspace />);
    await screen.findByRole("button", { name: /Design review/ });
    expect(screen.queryByRole("button", { name: "New event" })).not.toBeInTheDocument();
  });

  it("lists all events of a period and filters them in every view", async () => {
    search = new URLSearchParams("view=list&date=2099-03-01&span=90");
    vi.mocked(listEvents).mockResolvedValue(list([
      event(),
      event({ id: "g", title: "Gym", start: "2099-04-02T07:00+05:30", end: "2099-04-02T08:00+05:30", attendees: [], location: null }),
      event({ id: "h", title: "Holi", all_day: true, start: "2099-03-10", end: "2099-03-11", attendees: [], location: null }),
      event({ id: "m", title: "Vendor call", start: "2099-05-20T12:00+05:30", end: "2099-05-20T12:30+05:30", meet_link: "https://meet.google.com/x" }),
    ]));
    const user = userEvent.setup();
    render(<CalendarWorkspace />);
    const listEl = await screen.findByRole("list", { name: "All events" });
    expect(listEvents).toHaveBeenCalledWith("2099-03-01", "2099-05-30", {}, expect.anything()); // 90 days
    expect(within(listEl).getAllByRole("button")).toHaveLength(4);
    expect(screen.getByRole("tab", { name: "All events" })).toHaveAttribute("aria-selected", "true");

    await user.type(screen.getByRole("searchbox", { name: "Search events" }), "room 4");
    expect(within(listEl).getAllByRole("button").map((b) => b.textContent)).toEqual([expect.stringContaining("Design review"), expect.stringContaining("Vendor call")]);
    expect(screen.getByText(/Showing 2 of 4 events/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Video call" }));
    expect(within(listEl).getAllByRole("button")).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: /Clear filters/ }));
    expect(within(screen.getByRole("list", { name: "All events" })).getAllByRole("button")).toHaveLength(4);

    await user.click(screen.getByRole("radio", { name: "All-day" }));
    expect(within(screen.getByRole("list", { name: "All events" })).getAllByRole("button").map((b) => b.textContent)).toEqual([expect.stringContaining("Holi")]);

    await user.selectOptions(screen.getByRole("combobox", { name: "Period" }), "365");
    expect(replace).toHaveBeenLastCalledWith("/calendar?view=list&date=2099-03-01&span=365", { scroll: false });
  });

  it("says when filters hide everything and remembers toggles (not the search)", async () => {
    search = new URLSearchParams("view=list&date=2099-03-01");
    const user = userEvent.setup();
    const { unmount } = render(<CalendarWorkspace />);
    await screen.findByRole("list", { name: "All events" });
    await user.click(screen.getByRole("button", { name: "Needs my reply" }));
    expect(screen.getByText("No events match these filters in this period.")).toBeInTheDocument();
    unmount();
    render(<CalendarWorkspace />);
    expect(await screen.findByRole("button", { name: "Needs my reply" })).toHaveAttribute("aria-pressed", "true");
  });
});
