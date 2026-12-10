import { apiJson } from "@/services/api-client";
import type { Availability, CalendarEvent, CalendarInfo, CalendarStatus, DeletedEvent, EventInput, EventList, EventPatch } from "@/types/calendar";

const C = "/calendar";
const enc = encodeURIComponent;

export function getCalendarStatus(signal?: AbortSignal): Promise<CalendarStatus> {
  return apiJson<CalendarStatus>(`${C}/status`, { signal });
}
/** Google sign-in that adds Calendar to the user's Google connection; returns the URL to send the browser to. */
export function authorizeCalendar(access: "read" | "read_write", account?: string, returnTo = "/calendar"): Promise<{ authorization_url: string }> {
  return apiJson(`${C}/oauth/authorize`, { query: { access, account, return_to: returnTo } });
}
export function disconnectCalendar(): Promise<void> {
  return apiJson<void>(`${C}/connection`, { method: "DELETE" });
}
export function listCalendars(refresh = false, signal?: AbortSignal): Promise<CalendarInfo[]> {
  return apiJson<CalendarInfo[]>(`${C}/calendars`, { query: { refresh: refresh || undefined }, signal });
}
export function listEvents(start: string, end: string, opts: { q?: string } = {}, signal?: AbortSignal): Promise<EventList> {
  return apiJson<EventList>(`${C}/events`, { query: { start, end, q: opts.q || undefined }, signal });
}
export function getEvent(calendarId: string, eventId: string, signal?: AbortSignal): Promise<CalendarEvent> {
  return apiJson<CalendarEvent>(`${C}/events/${enc(calendarId)}/${enc(eventId)}`, { signal });
}
/** `idempotencyKey`: the same key never creates a second event (double clicks, retries). */
export function createEvent(body: EventInput, idempotencyKey: string): Promise<CalendarEvent> {
  return apiJson<CalendarEvent>(`${C}/events`, { method: "POST", body, headers: { "Idempotency-Key": idempotencyKey } });
}
export function updateEvent(calendarId: string, eventId: string, patch: EventPatch): Promise<CalendarEvent> {
  return apiJson<CalendarEvent>(`${C}/events/${enc(calendarId)}/${enc(eventId)}`, { method: "PATCH", body: patch });
}
export function deleteEvent(calendarId: string, eventId: string, notifyAttendees = true): Promise<DeletedEvent> {
  return apiJson<DeletedEvent>(`${C}/events/${enc(calendarId)}/${enc(eventId)}`, { method: "DELETE", query: { notify_attendees: notifyAttendees } });
}
export function checkAvailability(body: { start: string; end?: string; duration_minutes?: number }): Promise<Availability> {
  return apiJson<Availability>(`${C}/availability`, { method: "POST", body });
}
