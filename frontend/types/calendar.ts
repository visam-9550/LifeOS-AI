// Mirrors backend/app/schemas/calendar.py. Times are in the user's profile timezone: timed events as ISO with offset
// ("2026-11-30T15:00+05:30"), all-day events as dates ("2026-11-30", end exclusive).

export type CalendarAccess = "none" | "read" | "read_write";

export interface CalendarStatus {
  configured: boolean;
  connected: boolean;
  account: string | null;
  access: CalendarAccess;
  needs_reauth: boolean;
  google_accounts: string[];
  time_zone: string;
}

export interface CalendarInfo {
  id: string;
  name: string;
  primary: boolean;
  color: string;
  access_role: string;
  writable: boolean;
  time_zone: string | null;
  selected: boolean;
}

export interface Attendee {
  email: string;
  name: string | null;
  response: "needsAction" | "declined" | "tentative" | "accepted" | string;
  organizer: boolean;
  is_self: boolean;
  optional: boolean;
}

export interface CalendarEvent {
  id: string;
  calendar_id: string;
  calendar_name: string | null;
  title: string;
  description: string | null;
  location: string | null;
  all_day: boolean;
  start: string;
  end: string;
  status: string;
  attendees: Attendee[];
  organizer: string | null;
  organizer_self: boolean;
  html_link: string | null;
  meet_link: string | null;
  reminders_default: boolean;
  reminders: number[];
  recurring: boolean;
  color: string;
  busy: boolean;
  editable: boolean;
  when: string;
}

export interface EventList {
  items: CalendarEvent[];
  start: string;
  end: string;
  time_zone: string;
  calendars: CalendarInfo[];
  truncated: boolean;
}

export interface EventInput {
  title: string;
  start: string; // "YYYY-MM-DD" (all day) or "YYYY-MM-DDTHH:MM" in the profile timezone
  end?: string | null;
  duration_minutes?: number | null;
  all_day?: boolean;
  location?: string | null;
  description?: string | null;
  attendees?: string[] | null;
  reminders?: number[] | null;
  add_meet?: boolean;
  notify_attendees?: boolean;
  repeat?: string; // none | daily | weekdays | weekly | monthly | yearly (create only)
  calendar?: string | null;
}

export type EventPatch = Partial<Omit<EventInput, "calendar">>;

export interface Slot { start: string; end: string }
export interface Availability {
  start: string;
  end: string;
  time_zone: string;
  busy: Slot[];
  free: Slot[];
  requested_slot_free: boolean | null;
  conflicts: string[];
}

export interface DeletedEvent { id: string; title: string; when: string; notified: boolean }
