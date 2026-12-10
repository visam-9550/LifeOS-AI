"use client";

import { useEffect, useRef, useState } from "react";
import { MapPin, Video } from "lucide-react";
import {
  addDays, clockLabel, dayLabel, daysBetween, eventDays, eventsOn, hourLabel, inkOn, isAllDayRow, layoutDay, minutesOf, nowMinutesIn, toUtcDate,
  weekdayShort,
} from "@/lib/calendar-dates";
import { cn } from "@/lib/utils";
import type { CalendarEvent } from "@/types/calendar";

const HOUR_PX = 48;
const MAX_MONTH_CHIPS = 3;

interface Common {
  events: CalendarEvent[];
  today: string;
  onOpen: (ev: CalendarEvent) => void;
  onCreate?: (date: string, startMin?: number, allDay?: boolean) => void;
}

function timeOf(ev: CalendarEvent): string {
  return ev.all_day ? "All day" : clockLabel(minutesOf(ev.start));
}

function Chip({ ev, onOpen, compact }: { ev: CalendarEvent; onOpen: (e: CalendarEvent) => void; compact?: boolean }) {
  const solid = isAllDayRow(ev);
  return (
    <button type="button" onClick={(e) => { e.stopPropagation(); onOpen(ev); }} title={`${ev.title} · ${ev.when}`}
            className={cn("flex w-full min-w-0 items-center gap-1.5 rounded-md px-1.5 text-left text-xs outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
              compact ? "h-5" : "h-6", solid ? "font-medium" : "hover:bg-muted")}
            style={solid ? { background: ev.color, color: inkOn(ev.color) } : undefined}>
      {!solid && <span className="size-2 shrink-0 rounded-full" style={{ background: ev.color }} aria-hidden />}
      {!solid && <span className="shrink-0 tabular-nums text-muted-foreground">{clockLabel(minutesOf(ev.start))}</span>}
      <span className={cn("truncate", !ev.busy && "italic", ev.status === "tentative" && "opacity-70")}>{ev.title}</span>
    </button>
  );
}

// ---------------------------------------------------------------- month
export function MonthView({ events, today, start, focusMonth, onOpen, onCreate, onPickDay }: Common & { start: string; focusMonth: string; onPickDay: (d: string) => void }) {
  const days = Array.from({ length: 42 }, (_, i) => addDays(start, i));
  return (
    <div className="flex h-full min-h-[560px] flex-col overflow-hidden" role="grid" aria-label="Month">
      <div className="grid grid-cols-7 border-b" role="row">
        {days.slice(0, 7).map((d) => <div key={d} role="columnheader" className="py-2 text-center text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">{weekdayShort(d)}</div>)}
      </div>
      <div className="grid flex-1 grid-cols-7 grid-rows-6">
        {days.map((d) => {
          const items = eventsOn(events, d).sort((a, b) => Number(isAllDayRow(b)) - Number(isAllDayRow(a)) || a.start.localeCompare(b.start));
          const inMonth = d.slice(0, 7) === focusMonth;
          const isToday = d === today;
          return (
            <div key={d} role="gridcell" aria-label={dayLabel(d)} onClick={() => onCreate?.(d, 9 * 60)}
                 className={cn("group flex min-h-24 min-w-0 flex-col gap-0.5 border-r border-b p-1 transition-colors [&:nth-child(7n)]:border-r-0",
                   inMonth ? "bg-card" : "bg-muted/40", onCreate && "cursor-pointer hover:bg-accent/40")}>
              <button type="button" onClick={(e) => { e.stopPropagation(); onPickDay(d); }} aria-label={`Show ${dayLabel(d)}`}
                      className={cn("mb-0.5 flex size-7 items-center justify-center self-center rounded-full text-xs font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring sm:self-start",
                        isToday ? "bg-primary font-semibold text-primary-foreground" : inMonth ? "text-foreground hover:bg-muted" : "text-muted-foreground hover:bg-muted")}>
                {toUtcDate(d).getUTCDate()}
              </button>
              {/* phones: coloured dots; wider screens: event chips */}
              <div className="flex flex-wrap justify-center gap-0.5 sm:hidden" aria-hidden>
                {items.slice(0, 4).map((ev) => <span key={ev.calendar_id + ev.id} className="size-1.5 rounded-full" style={{ background: ev.color }} />)}
              </div>
              <div className="hidden min-w-0 space-y-0.5 sm:block">
                {items.slice(0, MAX_MONTH_CHIPS).map((ev) => <Chip key={ev.calendar_id + ev.id} ev={ev} onOpen={onOpen} compact />)}
                {items.length > MAX_MONTH_CHIPS && (
                  <button type="button" onClick={(e) => { e.stopPropagation(); onPickDay(d); }} className="w-full rounded px-1.5 text-left text-[11px] font-medium text-muted-foreground hover:bg-muted hover:text-foreground">
                    +{items.length - MAX_MONTH_CHIPS} more
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- day / week time grid
export function TimeGridView({ events, today, days, timeZone, onOpen, onCreate, onPickDay }: Common & { days: string[]; timeZone: string; onPickDay: (d: string) => void }) {
  const scroller = useRef<HTMLDivElement>(null);
  const [nowMin, setNowMin] = useState(() => nowMinutesIn(timeZone));
  useEffect(() => {
    const t = setInterval(() => setNowMin(nowMinutesIn(timeZone)), 60_000);
    return () => clearInterval(t);
  }, [timeZone]);
  // Open at 8:00, or earlier when an event of these days starts earlier, instead of at midnight.
  const earliest = Math.min(8 * 60, ...days.flatMap((d) => layoutDay(events, d).map((p) => p.top)));
  useEffect(() => {
    if (scroller.current) scroller.current.scrollTop = Math.max(0, (Math.max(0, earliest - 30) / 60) * HOUR_PX);
  }, [days[0], earliest]); // eslint-disable-line react-hooks/exhaustive-deps

  const allDay = events.filter(isAllDayRow);
  const single = days.length === 1;
  const minCol = single ? "minmax(0,1fr)" : "minmax(88px,1fr)";
  const cols = { gridTemplateColumns: `56px repeat(${days.length}, ${minCol})` };
  return (
    <div className="flex h-full min-h-0 flex-col overflow-x-auto">
      <div className={cn("flex min-h-0 flex-1 flex-col", !single && "min-w-[680px]")}>
        {/* header: weekday + date */}
        <div className="grid border-b" style={cols}>
          <div />
          {days.map((d) => (
            <button key={d} type="button" onClick={() => onPickDay(d)} disabled={single} aria-label={`Show ${dayLabel(d)}`}
                    className="flex flex-col items-center gap-0.5 py-2 outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-default">
              <span className={cn("text-[11px] font-semibold tracking-wider uppercase", d === today ? "text-gold-ink" : "text-muted-foreground")}>{weekdayShort(d)}</span>
              <span className={cn("flex size-8 items-center justify-center rounded-full text-base font-semibold", d === today ? "bg-primary text-primary-foreground" : "text-foreground")}>
                {toUtcDate(d).getUTCDate()}
              </span>
            </button>
          ))}
        </div>
        {/* all-day row */}
        {allDay.length > 0 && (
          <div className="grid border-b bg-muted/20" style={cols}>
            <div className="py-1.5 pr-2 text-right text-[10px] text-muted-foreground">all day</div>
            {days.map((d) => (
              <div key={d} className="min-w-0 space-y-0.5 border-l p-1">
                {allDay.filter((ev) => eventDays(ev).includes(d)).map((ev) => <Chip key={ev.calendar_id + ev.id} ev={ev} onOpen={onOpen} compact />)}
              </div>
            ))}
          </div>
        )}
        {/* hours */}
        <div ref={scroller} className="relative min-h-0 flex-1 overflow-y-auto">
          <div className="grid" style={{ ...cols, height: 24 * HOUR_PX }}>
            <div className="relative">
              {Array.from({ length: 23 }, (_, i) => i + 1).map((h) => (
                <span key={h} className="absolute right-2 -translate-y-1/2 text-[10px] text-muted-foreground tabular-nums" style={{ top: h * HOUR_PX }}>{hourLabel(h)}</span>
              ))}
            </div>
            {days.map((d) => (
              <div key={d} className={cn("relative border-l", d === today && "bg-gold/[0.04]")}
                   onClick={(e) => {
                     if (!onCreate) return;
                     const y = e.clientY - (e.currentTarget as HTMLElement).getBoundingClientRect().top;
                     onCreate(d, Math.max(0, Math.min(23 * 60 + 30, Math.floor((y / HOUR_PX) * 2) * 30)));
                   }}>
                {Array.from({ length: 24 }, (_, h) => <div key={h} className="pointer-events-none absolute inset-x-0 border-t border-border/70" style={{ top: h * HOUR_PX }} aria-hidden />)}
                {layoutDay(events, d).map(({ event: ev, top, bottom, col, cols: n }) => {
                  const short = bottom - top < 45;
                  return (
                    <button key={ev.calendar_id + ev.id} type="button" onClick={(e) => { e.stopPropagation(); onOpen(ev); }} title={`${ev.title} · ${ev.when}`}
                            className={cn("absolute overflow-hidden rounded-md border-l-[3px] px-1.5 text-left text-xs shadow-xs outline-none transition-[box-shadow,filter] hover:brightness-95 hover:shadow-md focus-visible:ring-2 focus-visible:ring-ring",
                              short ? "flex items-center gap-1 py-0" : "py-1", !ev.busy && "opacity-75")}
                            style={{ top: (top / 60) * HOUR_PX + 1, height: Math.max(18, ((bottom - top) / 60) * HOUR_PX - 2), left: `calc(${(col / n) * 100}% + 2px)`,
                                     width: `calc(${100 / n}% - 4px)`, background: `color-mix(in oklab, ${ev.color} 22%, var(--card))`, borderLeftColor: ev.color }}>
                      <span className="block truncate font-medium">{ev.title}</span>
                      <span className={cn("block truncate text-[11px] text-muted-foreground", short && "shrink-0")}>{clockLabel(top)}{!short && `–${clockLabel(Math.min(bottom, 24 * 60 - 1))}`}</span>
                      {!short && ev.location && bottom - top >= 75 && <span className="block truncate text-[11px] text-muted-foreground">{ev.location}</span>}
                    </button>
                  );
                })}
                {d === today && (
                  <div className="pointer-events-none absolute inset-x-0 z-10 flex items-center" style={{ top: (nowMin / 60) * HOUR_PX }} aria-hidden>
                    <span className="-ml-1 size-2.5 rounded-full bg-gold" />
                    <span className="h-0.5 flex-1 bg-gold" />
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- agenda
export function AgendaView({ events, today, start, onOpen }: Common & { start: string }) {
  const byDay = new Map<string, CalendarEvent[]>();
  for (const ev of events) {
    for (const d of eventDays(ev)) {
      if (d < start) continue;
      if (!byDay.has(d)) byDay.set(d, []);
      byDay.get(d)!.push(ev);
    }
  }
  const dates = [...byDay.keys()].sort();
  if (!dates.length) {
    return <p className="p-10 text-center text-sm text-muted-foreground">Nothing scheduled in the next 30 days.</p>;
  }
  return (
    <ol className="divide-y overflow-y-auto" aria-label="Agenda">
      {dates.map((d) => {
        const offset = daysBetween(today, d);
        const rel = offset === 0 ? "Today" : offset === 1 ? "Tomorrow" : null;
        return (
          <li key={d} className="grid gap-2 px-4 py-3 sm:grid-cols-[150px_1fr] sm:gap-4">
            <div className="flex items-baseline gap-2 sm:block">
              <p className={cn("text-sm font-semibold", d === today && "text-gold-ink")}>{rel ?? weekdayShort(d)}</p>
              <p className="text-xs text-muted-foreground">{dayLabel(d)}</p>
            </div>
            <ul className="space-y-1.5">
              {byDay.get(d)!.sort((a, b) => Number(isAllDayRow(b)) - Number(isAllDayRow(a)) || a.start.localeCompare(b.start)).map((ev) => (
                <li key={ev.calendar_id + ev.id}>
                  <button type="button" onClick={() => onOpen(ev)}
                          className="flex w-full items-start gap-3 rounded-lg border bg-card p-2.5 text-left shadow-xs outline-none transition-[border-color,box-shadow] hover:border-gold/40 hover:shadow-md focus-visible:ring-2 focus-visible:ring-ring">
                    <span className="mt-1 h-8 w-1 shrink-0 rounded-full" style={{ background: ev.color }} aria-hidden />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium">{ev.title}</span>
                      <span className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-muted-foreground">
                        <span>{isAllDayRow(ev) ? ev.when : `${timeOf(ev)} – ${clockLabel(minutesOf(ev.end))}`}</span>
                        {ev.location && <span className="flex min-w-0 items-center gap-1"><MapPin className="size-3 shrink-0" aria-hidden /><span className="truncate">{ev.location}</span></span>}
                        {ev.meet_link && <span className="flex items-center gap-1"><Video className="size-3" aria-hidden />Meet</span>}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </li>
        );
      })}
    </ol>
  );
}
