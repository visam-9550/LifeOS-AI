// LifeOS reminders and tasks shown in the calendar views as one extra, view-only "calendar".
import { clockLabel, dayLabel, minutesOf } from "@/lib/calendar-dates";
import type { AgendaItem } from "@/services/planner";
import type { CalendarEvent, CalendarInfo } from "@/types/calendar";

export const LIFEOS_CALENDAR_ID = "lifeos";
export const LIFEOS_CALENDAR: CalendarInfo = {
  id: LIFEOS_CALENDAR_ID, name: "LifeOS reminders & tasks", primary: false, color: "#d4a84f", access_role: "reader", writable: false, time_zone: null, selected: true,
};

const REPEAT: Record<string, string> = { daily: "every day", weekly: "every week", monthly: "every month" };

export function agendaToEvent(i: AgendaItem): CalendarEvent {
  const when = i.all_day ? `${dayLabel(i.start)} (due)` : `${dayLabel(i.start.slice(0, 10))}, ${clockLabel(minutesOf(i.start))}`;
  const detail = i.kind === "reminder"
    ? `Reminder${i.frequency && REPEAT[i.frequency] ? `, repeats ${REPEAT[i.frequency]}` : ""}. You get a notification in LifeOS at this time.`
    : `Task${i.priority ? ` · ${i.priority} priority` : ""} · ${i.status === "done" ? "done" : "open"}`;
  return {
    id: `${i.kind}:${i.id}:${i.start}`, calendar_id: LIFEOS_CALENDAR_ID, calendar_name: LIFEOS_CALENDAR.name,
    title: i.kind === "task" && i.status === "done" ? `✓ ${i.title}` : i.title, description: detail, location: null, all_day: i.all_day,
    start: i.start, end: i.end, status: "confirmed", attendees: [], organizer: null, organizer_self: true, html_link: null, meet_link: null,
    reminders_default: false, reminders: [], recurring: !!i.frequency && i.frequency !== "once", color: i.kind === "task" ? "#a9853c" : "#d4a84f",
    busy: true, editable: false, when, // drawn like other events; free/busy checks use Google Calendar only
  };
}
