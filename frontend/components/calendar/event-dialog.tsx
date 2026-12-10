"use client";

import { useMemo, useState } from "react";
import { toast } from "sonner";
import { Field, SelectField, TextField } from "@/components/finance/fields";
import { Spinner, errorMessage } from "@/components/finance/ui-states";
import { Button } from "@/components/ui/button";
import { DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { addDays, datePart, hm, minutesOf } from "@/lib/calendar-dates";
import { createEvent, updateEvent } from "@/services/calendar";
import type { CalendarEvent, CalendarInfo, EventInput } from "@/types/calendar";

export interface EventDraft {
  date: string;
  startMin?: number;
  allDay?: boolean;
}

const REPEATS = [
  { value: "none", label: "Does not repeat" },
  { value: "daily", label: "Every day" },
  { value: "weekdays", label: "Every weekday (Mon–Fri)" },
  { value: "weekly", label: "Every week" },
  { value: "monthly", label: "Every month" },
  { value: "yearly", label: "Every year" },
];

const REMINDERS = [
  { value: "default", label: "Calendar default" },
  { value: "none", label: "No reminder" },
  { value: "5", label: "5 minutes before" },
  { value: "10", label: "10 minutes before" },
  { value: "30", label: "30 minutes before" },
  { value: "60", label: "1 hour before" },
  { value: "1440", label: "1 day before" },
];

const boxClass = "min-h-20 rounded-lg border border-input bg-card px-3 py-2 shadow-xs focus-visible:border-gold focus-visible:ring-[3px] focus-visible:ring-gold/20";
const EMAIL = /^[^@\s<>]+@[^@\s<>]+\.[A-Za-z]{2,}$/;

function newKey(): string {
  try { return crypto.randomUUID(); } catch { return `${Date.now()}-${Math.random().toString(36).slice(2)}`; }
}

/**
 * Create or edit an event. Nothing is saved until the button is pressed; creating carries an idempotency key, so a double click or a retry
 * can never add the event twice. Guests receive Google's invitation email only when "Email guests" is on.
 */
export function EventDialogContent({ event, draft, calendars, onClose, onSaved }: {
  event?: CalendarEvent | null;
  draft?: EventDraft | null;
  calendars: CalendarInfo[];
  onClose: () => void;
  onSaved: (saved: CalendarEvent) => void;
}) {
  const editing = !!event;
  const writable = calendars.filter((c) => c.writable);
  const [key] = useState(newKey);
  const initial = useMemo(() => {
    if (event) {
      const allDay = event.all_day;
      return {
        title: event.title, allDay, date: datePart(event.start),
        endDate: allDay ? addDays(datePart(event.end), -1) : datePart(event.end),
        start: allDay ? "09:00" : hm(minutesOf(event.start)), end: allDay ? "10:00" : hm(minutesOf(event.end)),
        calendar: event.calendar_id, location: event.location ?? "", description: event.description ?? "",
        guests: event.attendees.filter((a) => !a.is_self).map((a) => a.email).join(", "),
        reminder: event.reminders_default ? "default" : event.reminders.length ? String(event.reminders[0]) : "none",
      };
    }
    const s = draft?.startMin ?? 9 * 60;
    const date = draft?.date ?? "";
    return { title: "", allDay: !!draft?.allDay, date, endDate: date, start: hm(s), end: hm(Math.min(s + 60, 24 * 60 - 1)),
             calendar: writable.find((c) => c.primary)?.id ?? writable[0]?.id ?? "", location: "", description: "", guests: "", reminder: "default" };
  }, [event, draft, writable]);

  const [f, setF] = useState(initial);
  const [notify, setNotify] = useState(true);
  const [meet, setMeet] = useState(false);
  const [repeat, setRepeat] = useState("none");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF((prev) => ({ ...prev, [k]: v }));

  const guests = f.guests.split(/[,;\s]+/).map((g) => g.trim()).filter(Boolean);
  const badGuest = guests.find((g) => !EMAIL.test(g));
  // A timed event whose end time is earlier than its start ends the next day (e.g. 22:00 - 01:00).
  const overnight = !f.allDay && !!f.start && !!f.end && f.end < f.start;
  const endError = !f.date ? null
    : f.allDay ? (f.endDate && f.endDate < f.date ? "The last day can't be before the first." : null)
    : f.end === f.start ? "The event must end after it starts." : null;
  const invalid = !f.title.trim() || !f.date || !!endError || !!badGuest || (!editing && !f.calendar);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (invalid) return;
    setBusy(true);
    setFailure(null);
    const timing = f.allDay
      ? { all_day: true, start: f.date, end: f.endDate && f.endDate !== f.date ? f.endDate : null }
      : { all_day: false, start: `${f.date}T${f.start}`, end: `${overnight ? addDays(f.date, 1) : f.date}T${f.end}` };
    const reminders = f.reminder === "default" ? null : f.reminder === "none" ? [] : [Number(f.reminder)];
    const body: EventInput = {
      title: f.title.trim(), ...timing, location: f.location.trim() || (editing ? "" : null), description: f.description.trim() || (editing ? "" : null),
      attendees: guests.length || editing ? guests : null, reminders, notify_attendees: notify, add_meet: meet, ...(editing ? {} : { repeat }),
    };
    try {
      const saved = editing ? await updateEvent(event!.calendar_id, event!.id, body) : await createEvent({ ...body, calendar: f.calendar }, key);
      toast.success(editing ? "Event updated." : `Added “${saved.title}” to your calendar.`);
      onSaved(saved);
    } catch (err) {
      setFailure(errorMessage(err));
      setBusy(false);
    }
  }

  const input = "flex h-10 w-full min-w-0 rounded-lg border border-input bg-card px-3 py-1 text-sm shadow-xs outline-none focus-visible:border-gold focus-visible:ring-[3px] focus-visible:ring-gold/20";
  return (
    <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-lg">
      <form onSubmit={submit} className="grid gap-4" noValidate>
        <DialogHeader>
          <DialogTitle>{editing ? "Edit event" : "New event"}</DialogTitle>
          <DialogDescription>{editing ? "Changes are saved to Google Calendar." : "The event is added to your Google Calendar."}</DialogDescription>
        </DialogHeader>

        <TextField id="ev-title" label="Title" required autoFocus value={f.title} onChange={(e) => set("title", e.target.value)} maxLength={300} placeholder="Add a title" />

        <div className="flex items-center justify-between gap-3 rounded-lg border bg-muted/40 px-3 py-2">
          <label htmlFor="ev-allday" className="text-sm font-medium">All day</label>
          <Switch id="ev-allday" checked={f.allDay} onCheckedChange={(v) => set("allDay", v)} />
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <Field id="ev-date" label={f.allDay ? "First day" : "Date"}>
            <input id="ev-date" type="date" required value={f.date} className={input}
                   onChange={(e) => { const v = e.target.value; setF((p) => ({ ...p, date: v, endDate: !p.endDate || p.endDate < v ? v : p.endDate })); }} />
          </Field>
          {f.allDay ? (
            <Field id="ev-enddate" label="Last day" error={endError ?? undefined}>
              <input id="ev-enddate" type="date" value={f.endDate} min={f.date} onChange={(e) => set("endDate", e.target.value)} className={input} />
            </Field>
          ) : (
            <div className="grid grid-cols-2 gap-2">
              <Field id="ev-start" label="Starts"><input id="ev-start" type="time" step={300} value={f.start} onChange={(e) => set("start", e.target.value)} className={input} /></Field>
              <Field id="ev-end" label="Ends"><input id="ev-end" type="time" step={300} value={f.end} onChange={(e) => set("end", e.target.value)} className={input} aria-invalid={!!endError} /></Field>
            </div>
          )}
        </div>
        {!f.allDay && (endError || overnight) && (
          <p role={endError ? "alert" : "note"} className={endError ? "-mt-2 text-xs text-destructive" : "-mt-2 text-xs text-muted-foreground"}>
            {endError ?? "Ends the next day."}
          </p>
        )}

        {!editing && writable.length > 1 && (
          <SelectField id="ev-calendar" label="Calendar" value={f.calendar} onChange={(e) => set("calendar", e.target.value)}
                       options={writable.map((c) => ({ value: c.id, label: c.primary ? `${c.name} (primary)` : c.name }))} />
        )}

        <TextField id="ev-location" label="Location (optional)" value={f.location} onChange={(e) => set("location", e.target.value)} maxLength={500} placeholder="Address or room" />

        <Field id="ev-guests" label="Guests (optional)" error={badGuest ? `"${badGuest}" is not an email address.` : undefined}
               hint="Email addresses, separated by commas.">
          <input id="ev-guests" value={f.guests} onChange={(e) => set("guests", e.target.value)} className={input} placeholder="name@example.com" aria-invalid={!!badGuest} />
        </Field>
        {guests.length > 0 && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={notify} onChange={(e) => setNotify(e.target.checked)} className="size-4 accent-[#d4a84f]" />
            Email the guests {editing ? "about the changes" : "an invitation"}
          </label>
        )}

        {!editing && <SelectField id="ev-repeat" label="Repeat" value={repeat} onChange={(e) => setRepeat(e.target.value)} options={REPEATS} />}

        <div className="grid gap-3 sm:grid-cols-2">
          <SelectField id="ev-reminder" label="Reminder" value={f.reminder} onChange={(e) => set("reminder", e.target.value)} options={REMINDERS} />
          {!(editing && event?.meet_link) && (
            <label className="flex items-center gap-2 self-end pb-2 text-sm">
              <input type="checkbox" checked={meet} onChange={(e) => setMeet(e.target.checked)} className="size-4 accent-[#d4a84f]" />
              Add a Google Meet link
            </label>
          )}
        </div>

        <Field id="ev-description" label="Description (optional)">
          <Textarea id="ev-description" value={f.description} onChange={(e) => set("description", e.target.value)} maxLength={5000} rows={3} className={boxClass} />
        </Field>

        {failure && <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">{failure}</p>}
        <DialogFooter>
          <Button type="button" variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button type="submit" disabled={busy || invalid}>{busy ? <Spinner label="Saving" /> : editing ? "Save changes" : "Create event"}</Button>
        </DialogFooter>
      </form>
    </DialogContent>
  );
}
