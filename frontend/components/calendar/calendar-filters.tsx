"use client";

import { CalendarDays, ChevronDown, Search, SlidersHorizontal, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { NO_FILTERS, TOGGLES, activeFilterCount, type EventFilters, type EventKind } from "@/lib/calendar-filters";
import { cn } from "@/lib/utils";
import type { CalendarInfo } from "@/types/calendar";

const KINDS: { value: EventKind; label: string }[] = [
  { value: "any", label: "All types" },
  { value: "timed", label: "Timed" },
  { value: "all_day", label: "All-day" },
];

/** Search, calendars, type and quick toggles. Applies at once to whatever view is open; "Showing x of y" says how much is filtered out. */
export function CalendarFilterBar({ filters, onChange, calendars, hidden, onToggleCalendar, onShowAllCalendars, shown, total }: {
  filters: EventFilters;
  onChange: (next: EventFilters) => void;
  calendars: CalendarInfo[];
  hidden: string[];
  onToggleCalendar: (id: string) => void;
  onShowAllCalendars: () => void;
  shown: number;
  total: number;
}) {
  const set = <K extends keyof EventFilters>(k: K, v: EventFilters[K]) => onChange({ ...filters, [k]: v });
  const visibleCals = calendars.filter((c) => !hidden.includes(c.id)).length;
  const active = activeFilterCount(filters) + (hidden.length ? 1 : 0);
  return (
    <div className="surface-card space-y-2.5 p-3" role="search" aria-label="Filter events">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-0 flex-1 basis-56">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <input type="search" value={filters.q} onChange={(e) => set("q", e.target.value)} placeholder="Search events, places, guests…" aria-label="Search events"
                 className="h-9 w-full rounded-lg border border-input bg-card pr-8 pl-9 [&::-webkit-search-cancel-button]:appearance-none text-sm shadow-xs outline-none placeholder:text-muted-foreground focus-visible:border-gold focus-visible:ring-[3px] focus-visible:ring-gold/20" />
          {filters.q && (
            <button type="button" aria-label="Clear search" onClick={() => set("q", "")} className="absolute top-1/2 right-2 -translate-y-1/2 rounded p-0.5 text-muted-foreground hover:text-foreground">
              <X className="size-4" />
            </button>
          )}
        </div>

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="secondary" size="sm" className="h-9"><CalendarDays />{hidden.length ? `${visibleCals} of ${calendars.length} calendars` : "All calendars"}<ChevronDown className="opacity-60" /></Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="w-64">
            <DropdownMenuLabel>Show events from</DropdownMenuLabel>
            {calendars.map((c) => (
              <DropdownMenuCheckboxItem key={c.id} checked={!hidden.includes(c.id)} onSelect={(e) => e.preventDefault()} onCheckedChange={() => onToggleCalendar(c.id)}>
                <span className="size-2.5 shrink-0 rounded-sm" style={{ background: c.color }} aria-hidden />
                <span className="min-w-0 flex-1 truncate">{c.name}</span>
              </DropdownMenuCheckboxItem>
            ))}
            {hidden.length > 0 && (
              <>
                <DropdownMenuSeparator />
                <button type="button" onClick={onShowAllCalendars} className="w-full rounded-md px-2 py-1.5 text-left text-sm text-gold-ink hover:bg-accent">Show all calendars</button>
              </>
            )}
          </DropdownMenuContent>
        </DropdownMenu>

        <div role="radiogroup" aria-label="Event type" className="flex rounded-lg border bg-card p-0.5 shadow-xs">
          {KINDS.map((k) => (
            <button key={k.value} type="button" role="radio" aria-checked={filters.kind === k.value} onClick={() => set("kind", k.value)}
                    className={cn("rounded-md px-2.5 py-1 text-xs font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
                      filters.kind === k.value ? "bg-muted text-foreground" : "text-muted-foreground hover:text-foreground")}>
              {k.label}
            </button>
          ))}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        <SlidersHorizontal className="mr-0.5 size-3.5 text-muted-foreground" aria-hidden />
        {TOGGLES.map((t) => (
          <button key={t.key} type="button" aria-pressed={filters[t.key]} onClick={() => set(t.key, !filters[t.key])}
                  className={cn("rounded-full border px-2.5 py-1 text-xs font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
                    filters[t.key] ? "border-gold/50 bg-ai text-ai-foreground" : "bg-card text-muted-foreground hover:border-foreground/20 hover:text-foreground")}>
            {t.label}
          </button>
        ))}
        <span className="ml-auto flex items-center gap-2 text-xs text-muted-foreground" aria-live="polite">
          {active > 0 ? <>Showing {shown} of {total} event{total === 1 ? "" : "s"}</> : <>{total} event{total === 1 ? "" : "s"}</>}
          {active > 0 && (
            <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={() => { onChange({ ...NO_FILTERS }); onShowAllCalendars(); }}>
              <X />Clear filters
            </Button>
          )}
        </span>
      </div>
    </div>
  );
}
