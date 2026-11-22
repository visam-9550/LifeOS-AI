"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Field, SelectField, TextField } from "@/components/finance/fields";
import { Spinner, errorMessage } from "@/components/finance/ui-states";
import { Button } from "@/components/ui/button";
import { DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { localInputToIso } from "@/lib/email-format";
import { actionItemToReminder, actionItemToTask } from "@/services/email";
import type { ActionItem, TaskPriority } from "@/types/email";

export type Convert = { kind: "task" | "reminder"; item: ActionItem };

/** Dialog for the two conversions. Nothing is created until the user presses the button. */
export function ConvertDialogContent({ convert, onClose, onDone }: { convert: Convert; onClose: () => void; onDone: () => void }) {
  const isTask = convert.kind === "task";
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
          <DialogTitle>{isTask ? "Make this a task" : "Set a reminder"}</DialogTitle>
          <DialogDescription className="whitespace-pre-wrap break-words">{convert.item.text}</DialogDescription>
        </DialogHeader>
        {isTask ? (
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
          <Button type="submit" disabled={busy || (!isTask && !remindAt)}>{busy ? <Spinner label="Saving" /> : isTask ? "Create task" : "Create reminder"}</Button>
        </DialogFooter>
      </form>
    </DialogContent>
  );
}
