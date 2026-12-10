"use client";

import { useState } from "react";
import { Bell, CalendarDays, Check, CircleHelp, Clock, ExternalLink, MapPin, Pencil, Repeat, Trash2, Users, Video, X } from "lucide-react";
import { toast } from "sonner";
import { Spinner, errorMessage } from "@/components/finance/ui-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { cleanRichText } from "@/lib/email-body";
import { deleteEvent } from "@/services/calendar";
import type { Attendee, CalendarEvent } from "@/types/calendar";

const RESPONSE: Record<string, { label: string; icon: typeof Check; className: string }> = {
  accepted: { label: "Going", icon: Check, className: "text-success" },
  declined: { label: "Declined", icon: X, className: "text-destructive" },
  tentative: { label: "Maybe", icon: CircleHelp, className: "text-warning" },
  needsAction: { label: "Awaiting reply", icon: Clock, className: "text-muted-foreground" },
};

function reminderText(ev: CalendarEvent): string {
  if (ev.reminders_default) return "Calendar default reminders";
  if (!ev.reminders.length) return "No reminders";
  return ev.reminders.map((m) => (m >= 1440 && m % 1440 === 0 ? `${m / 1440} day${m === 1440 ? "" : "s"}` : m >= 60 && m % 60 === 0 ? `${m / 60} h` : `${m} min`) + " before").join(", ");
}

function Guest({ a }: { a: Attendee }) {
  const r = RESPONSE[a.response] ?? RESPONSE.needsAction;
  const Icon = r.icon;
  return (
    <li className="flex items-center justify-between gap-2 text-sm">
      <span className="min-w-0 truncate">{a.name || a.email}{a.is_self && <span className="text-muted-foreground"> (you)</span>}{a.organizer && <span className="text-muted-foreground"> · organiser</span>}</span>
      <span className={`flex shrink-0 items-center gap-1 text-xs ${r.className}`}><Icon className="size-3.5" aria-hidden />{r.label}</span>
    </li>
  );
}

/** Read-only view of an event, with Edit / Delete when the user may change it. Descriptions are shown as plain text (never as HTML). */
export function EventDetailsContent({ event, canEdit, onEdit, onDeleted, onClose }: {
  event: CalendarEvent;
  canEdit: boolean;
  onEdit: () => void;
  onDeleted: () => void;
  onClose: () => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const [notify, setNotify] = useState(true);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const guests = event.attendees;
  const editable = canEdit && event.editable;
  const description = event.description ? cleanRichText(event.description) : "";

  async function remove() {
    setBusy(true);
    setFailure(null);
    try {
      const out = await deleteEvent(event.calendar_id, event.id, notify);
      toast.success(`Deleted “${out.title}”.` + (out.notified ? " Guests were notified." : ""));
      onDeleted();
    } catch (err) {
      setFailure(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-lg">
      <DialogHeader className="pr-6">
        <div className="flex items-start gap-3">
          <span className="mt-1.5 size-3 shrink-0 rounded-sm" style={{ background: event.color }} aria-hidden />
          <div className="min-w-0 space-y-1">
            <DialogTitle className="text-xl leading-snug break-words">{event.title}</DialogTitle>
            <DialogDescription className="text-sm">{event.when}</DialogDescription>
          </div>
        </div>
      </DialogHeader>

      <div className="space-y-3 text-sm">
        <div className="flex flex-wrap gap-1.5">
          {event.recurring && <Badge variant="pending"><Repeat className="size-3" aria-hidden />Repeating</Badge>}
          {!event.busy && <Badge variant="pending">Shown as free</Badge>}
          {event.status === "tentative" && <Badge variant="warning">Tentative</Badge>}
          {!event.editable && <Badge variant="outline">View only</Badge>}
        </div>
        {event.meet_link && (
          <Button asChild className="w-full sm:w-auto"><a href={event.meet_link} target="_blank" rel="noopener noreferrer"><Video />Join Google Meet</a></Button>
        )}
        {event.location && <p className="flex gap-2.5"><MapPin className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden /><span className="break-words">{event.location}</span></p>}
        <p className="flex gap-2.5"><CalendarDays className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden /><span>{event.calendar_name ?? "Calendar"}</span></p>
        <p className="flex gap-2.5"><Bell className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden /><span>{reminderText(event)}</span></p>
        {guests.length > 0 && (
          <div className="flex gap-2.5">
            <Users className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
            <div className="min-w-0 flex-1 space-y-1.5">
              <p>{guests.length} guest{guests.length === 1 ? "" : "s"} · {guests.filter((a) => a.response === "accepted").length} going</p>
              <ul className="max-h-40 space-y-1 overflow-y-auto rounded-lg border bg-muted/30 p-2.5" aria-label="Guests">{guests.map((a) => <Guest key={a.email} a={a} />)}</ul>
            </div>
          </div>
        )}
        {description && <p className="max-h-48 overflow-y-auto rounded-lg border bg-muted/30 p-3 break-words whitespace-pre-wrap text-muted-foreground">{description}</p>}
      </div>

      {confirming && (
        <div role="alertdialog" aria-label="Delete this event?" className="space-y-3 rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-sm">
          <p className="font-medium">Delete this event{event.recurring ? " (this occurrence only)" : ""}?</p>
          {guests.length > 0 && (
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={notify} onChange={(e) => setNotify(e.target.checked)} className="size-4 accent-[#d4a84f]" />
              Email the guests that it was cancelled
            </label>
          )}
          <div className="flex justify-end gap-2">
            <Button variant="outline" size="sm" onClick={() => setConfirming(false)} disabled={busy}>Keep it</Button>
            <Button variant="destructive" size="sm" onClick={() => void remove()} disabled={busy}>{busy ? <Spinner label="Deleting" /> : "Delete event"}</Button>
          </div>
        </div>
      )}
      {failure && <p role="alert" className="text-sm text-destructive">{failure}</p>}

      <DialogFooter className="gap-2 sm:justify-between">
        {event.html_link ? (
          <Button asChild variant="ghost" size="sm"><a href={event.html_link} target="_blank" rel="noopener noreferrer"><ExternalLink />Open in Google Calendar</a></Button>
        ) : <span />}
        <div className="flex gap-2">
          {editable && !confirming && <Button variant="outline" size="sm" onClick={() => setConfirming(true)}><Trash2 />Delete</Button>}
          {editable ? <Button size="sm" onClick={onEdit}><Pencil />Edit</Button> : <Button variant="outline" size="sm" onClick={onClose}>Close</Button>}
        </div>
      </DialogFooter>
    </DialogContent>
  );
}
