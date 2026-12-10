"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Field, SelectField, TextField } from "@/components/finance/fields";
import { Spinner, errorMessage } from "@/components/finance/ui-states";
import { Button } from "@/components/ui/button";
import { DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { localInputToIso } from "@/lib/email-format";
import { actionItemToEvent, actionItemToReminder, actionItemToTask } from "@/services/email";
import type { ActionItem, TaskPriority } from "@/types/email";

export type Convert = { kind: "task" | "reminder" | "event"; item: ActionItem };

/** Dialog for the two conversions. Nothing is created until the user presses the button. */
export function ConvertDialogContent({ convert, onClose, onDone }: { convert: Convert; onClose: () => void; onDone: () => void }) {
  const isTask = convert.kind === "task";
  const isEvent = convert.kind === "event";
  const [eventDate, setEventDate] = useState(convert.item.deadline_date ?? "");
  const [eventTime, setEventTime] = useState("");
  const [duration, setDuration] = useState("60");
  const [due, setDue] = useState("");
  const [priority, setPriority] = useState<TaskPriority>("medium");
  const [remindAt, setRemindAt] = useState("");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setFailure(null);
    try {
      if (isEvent) {
        const out = await actionItemToEvent(convert.item.id, eventTime ? { start: `${eventDate}T${eventTime}`, duration_minutes: Number(duration) } : { start: eventDate });
        const when = typeof out.created?.when === "string" ? ` (${out.created.when})` : "";
        toast.success(`Added to Google Calendar${when}.`);
        onDone();
        return;
      }
      if (isTask) await actionItemToTask(convert.item.id, { ...(due ? { due_date: due } : {}), priority });
      else await actionItemToReminder(convert.item.id, localInputToIso(remindAt));
      toast.success(isTask ? "Task created in your Planner." : "Reminder created in your Planner.");
      onDone();
    } catch (err) {
      setFailure(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <DialogContent>
      <form onSubmit={submit} className="grid gap-4">
        <DialogHeader>
          <DialogTitle>{isEvent ? "Add to Google Calendar" : isTask ? "Make this a task" : "Set a reminder"}</DialogTitle>
          <DialogDescription className="whitespace-pre-wrap break-words">{convert.item.text}</DialogDescription>
        </DialogHeader>
        {isEvent ? (
          <div className="grid gap-3 sm:grid-cols-3">
            <Field id="convert-event-date" label="Date">
              <input id="convert-event-date" type="date" required value={eventDate} onChange={(e) => setEventDate(e.target.value)} className="flex h-10 w-full rounded-lg border border-input bg-card px-3 py-1 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50" />
            </Field>
            <Field id="convert-event-time" label="Time (optional)">
              <input id="convert-event-time" type="time" value={eventTime} onChange={(e) => setEventTime(e.target.value)} className="flex h-10 w-full rounded-lg border border-input bg-card px-3 py-1 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50" />
            </Field>
            <SelectField id="convert-event-duration" label="Length" value={duration} onChange={(e) => setDuration(e.target.value)} disabled={!eventTime}
                         options={[{ value: "30", label: "30 min" }, { value: "60", label: "1 hour" }, { value: "90", label: "1.5 hours" }, { value: "120", label: "2 hours" }]} />
            <p className="text-xs text-muted-foreground sm:col-span-3">{eventTime ? "A timed event in your profile timezone." : "Without a time, it becomes an all-day event."}</p>
          </div>
        ) : isTask ? (
          <>
            <TextField id="convert-due" label="Due date (optional)" type="date" value={due} onChange={(e) => setDue(e.target.value)}
                       hint={convert.item.deadline_text ? `Left empty, the deadline found in the email is used: "${convert.item.deadline_text}".` : "Left empty, the task has no due date."} />
            <SelectField id="convert-priority" label="Priority" value={priority} onChange={(e) => setPriority(e.target.value as TaskPriority)}
                         options={[{ value: "low", label: "Low" }, { value: "medium", label: "Medium" }, { value: "high", label: "High" }]} />
          </>
        ) : (
          <Field id="convert-remind" label="Remind me at">
            <input id="convert-remind" type="datetime-local" required value={remindAt} onChange={(e) => setRemindAt(e.target.value)}
                   className="flex h-10 w-full rounded-lg border border-input bg-transparent px-3 py-1 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50" />
          </Field>
        )}
        {failure && <p role="alert" className="text-sm text-destructive">{failure}</p>}
        <DialogFooter>
          <Button type="button" variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button type="submit" disabled={busy || (isEvent ? !eventDate : !isTask && !remindAt)}>{busy ? <Spinner label="Saving" /> : isEvent ? "Add event" : isTask ? "Create task" : "Create reminder"}</Button>
        </DialogFooter>
      </form>
    </DialogContent>
  );
}
