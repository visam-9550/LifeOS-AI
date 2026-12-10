"use client";

import { ArrowDownUp, MapPin, Repeat, Users, Video } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { clockLabel, datePart, daysBetween, dayLabel, isAllDayRow, minutesOf, weekdayShort } from "@/lib/calendar-dates";
import { myResponse } from "@/lib/calendar-filters";
import { cn } from "@/lib/utils";
import type { CalendarEvent } from "@/types/calendar";

const REPLY: Record<string, { label: string; variant: "success" | "danger" | "warning" | "info" }> = {
  accepted: { label: "Going", variant: "success" },
  declined: { label: "Declined", variant: "danger" },
  tentative: { label: "Maybe", variant: "warning" },
  needsAction: { label: "Needs reply", variant: "info" },
};

function timeText(ev: CalendarEvent): string {
  if (ev.all_day) return "All day";
  if (isAllDayRow(ev)) return ev.when;
  return `${clockLabel(minutesOf(ev.start))} – ${clockLabel(minutesOf(ev.end))}`;
}

/**
 * Every event of the chosen period as one list, grouped by the day it starts (an event that began before the period is listed on its first day).
 * Each event appears once, with its calendar, place, guests, video link and my reply to the invitation.
 */
export function ListView({ events, today, start, newestFirst, onToggleOrder, onOpen, filtered, onClear }: {
  events: CalendarEvent[];
  today: string;
  start: string;
  newestFirst: boolean;
  onToggleOrder: () => void;
  onOpen: (ev: CalendarEvent) => void;
  filtered: boolean;
  onClear: () => void;
}) {
  const groups = new Map<string, CalendarEvent[]>();
  for (const ev of events) {
    const day = datePart(ev.start) < start ? start : datePart(ev.start);
    if (!groups.has(day)) groups.set(day, []);
    groups.get(day)!.push(ev);
  }
  const days = [...groups.keys()].sort();
  if (newestFirst) days.reverse();

  if (!days.length) {
    return (
      <div className="flex flex-col items-center gap-3 p-12 text-center text-sm text-muted-foreground">
        <p>{filtered ? "No events match these filters in this period." : "Nothing scheduled in this period."}</p>
        {filtered && <Button variant="secondary" size="sm" onClick={onClear}>Clear filters</Button>}
      </div>
    );
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center justify-between border-b px-4 py-2 text-xs text-muted-foreground">
        <span>{events.length} event{events.length === 1 ? "" : "s"} on {days.length} day{days.length === 1 ? "" : "s"}</span>
        <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={onToggleOrder} aria-label={newestFirst ? "Show earliest first" : "Show latest first"}>
          <ArrowDownUp />{newestFirst ? "Latest first" : "Earliest first"}
        </Button>
      </div>
      <ol className="min-h-0 flex-1 overflow-y-auto" aria-label="All events">
        {days.map((d) => {
          const offset = daysBetween(today, d);
          const rel = offset === 0 ? "Today" : offset === 1 ? "Tomorrow" : offset === -1 ? "Yesterday" : null;
          const items = groups.get(d)!.sort((a, b) => Number(isAllDayRow(b)) - Number(isAllDayRow(a)) || a.start.localeCompare(b.start));
          if (newestFirst) items.reverse();
          return (
            <li key={d}>
              <h3 className={cn("sticky top-0 z-10 flex items-baseline gap-2 border-b bg-muted/80 px-4 py-1.5 text-xs font-semibold backdrop-blur", d < today && "text-muted-foreground")}>
                <span className={cn(d === today && "text-gold-ink")}>{rel ?? weekdayShort(d)}</span>
                <span className="font-normal text-muted-foreground">{dayLabel(d)}</span>
                <span className="ml-auto font-normal text-muted-foreground">{items.length}</span>
              </h3>
              <ul className="divide-y">
                {items.map((ev) => {
                  const reply = myResponse(ev);
                  const guests = ev.attendees.filter((a) => !a.is_self).length;
                  const past = ev.all_day ? datePart(ev.end) <= today : datePart(ev.end) < today; // all-day ends are exclusive
                  return (
                    <li key={ev.calendar_id + ev.id}>
                      <button type="button" onClick={() => onOpen(ev)}
                              className={cn("grid w-full grid-cols-[4px_1fr] gap-x-3 px-4 py-2.5 text-left outline-none transition-colors hover:bg-accent/50 focus-visible:bg-accent/60 sm:grid-cols-[4px_150px_1fr_auto] sm:items-center",
                                (past || reply === "declined") && "opacity-60")}>
                        <span className="row-span-2 h-full min-h-9 rounded-full sm:row-span-1" style={{ background: ev.color }} aria-hidden />
                        <span className="text-xs tabular-nums text-muted-foreground sm:text-sm">{timeText(ev)}</span>
                        <span className="min-w-0 sm:col-start-3">
                          <span className={cn("block truncate text-sm font-medium", reply === "declined" && "line-through")}>{ev.title}</span>
                          <span className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-muted-foreground">
                            <span className="truncate">{ev.calendar_name}</span>
                            {ev.location && <span className="flex min-w-0 items-center gap-1"><MapPin className="size-3 shrink-0" aria-hidden /><span className="truncate">{ev.location}</span></span>}
                            {guests > 0 && <span className="flex items-center gap-1"><Users className="size-3" aria-hidden />{guests}</span>}
                            {ev.meet_link && <span className="flex items-center gap-1"><Video className="size-3" aria-hidden />Meet</span>}
                            {ev.recurring && <span className="flex items-center gap-1"><Repeat className="size-3" aria-hidden />Repeats</span>}
                          </span>
                        </span>
                        <span className="col-start-2 mt-1 flex flex-wrap gap-1 sm:col-start-4 sm:mt-0">
                          {reply && REPLY[reply] && <Badge variant={REPLY[reply].variant}>{REPLY[reply].label}</Badge>}
                          {!ev.busy && <Badge variant="pending">Free</Badge>}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
