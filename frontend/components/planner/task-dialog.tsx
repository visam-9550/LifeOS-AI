"use client";

import { useState } from "react";
import { Plus, Sparkles, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { Field, SelectField, TextField } from "@/components/finance/fields";
import { Spinner, errorMessage } from "@/components/finance/ui-states";
import { Button } from "@/components/ui/button";
import { DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { dueValue, localParts, minutesLabel, parseMinutes } from "@/lib/planner";
import { cn } from "@/lib/utils";
import { addSubtask, breakDownTask, createTask, deleteSubtask, deleteTask, updateSubtask, updateTask } from "@/services/planner";
import type { Priority, Task } from "@/types/planner";

const PRIORITIES = [{ value: "high", label: "High" }, { value: "medium", label: "Medium" }, { value: "low", label: "Low" }];

/**
 * Create or edit a task: title, notes, due date (and optional time), priority, estimate, list, and a checklist of steps with an
 * AI "Suggest steps" button. Steps are saved as they are changed; the other fields when Save is pressed.
 */
export function TaskDialogContent({ task, timeZone, lists, defaults, onSaved, onClose }: {
  task?: Task; timeZone: string; lists: string[]; defaults?: { date?: string; list?: string }; onSaved: (t: Task | null) => void; onClose: () => void;
}) {
  const initial = task?.due_at ? localParts(task.due_at, timeZone) : { date: defaults?.date ?? "", time: "" };
  const [current, setCurrent] = useState<Task | undefined>(task);
  const [title, setTitle] = useState(task?.title ?? "");
  const [notes, setNotes] = useState(task?.description ?? "");
  const [date, setDate] = useState(initial.date);
  const [time, setTime] = useState(task?.due_date_only ? "" : initial.time);
  const [priority, setPriority] = useState<Priority>(task?.priority ?? "medium");
  const [estimate, setEstimate] = useState(task?.estimate_minutes ? minutesLabel(task.estimate_minutes) : "");
  const [list, setList] = useState(task?.list_name ?? defaults?.list ?? "");
  const [newStep, setNewStep] = useState("");
  const [draftSteps, setDraftSteps] = useState<string[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const minutes = parseMinutes(estimate);
  const estimateBad = estimate.trim() !== "" && (minutes === null || minutes < 5 || minutes > 600);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!title.trim()) return setError("Give the task a title.");
    if (estimateBad) return setError("Estimate: use minutes or hours, e.g. 45, 1h, 1h 30m (5 minutes to 10 hours).");
    if (time && !date) return setError("Pick a date for that time.");
    setBusy("save");
    setError(null);
    try {
      const due = dueValue(date, time);
      const body = { title: title.trim(), description: notes.trim() || null, priority, estimate_minutes: minutes, list_name: list.trim() || null };
      const saved = current
        ? await updateTask(current.id, { ...body, ...(due ? { due_date: due } : { clear_due: !!current.due_at }) })
        : await createTask({ ...body, due_date: due, subtasks: draftSteps });
      toast.success(current ? "Task saved." : "Task added.");
      onSaved(saved);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function step(job: () => Promise<Task>, label: string) {
    setBusy(label);
    setError(null);
    try {
      const t = await job();
      setCurrent(t);
      onSaved(t);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  function addStep() {
    const t = newStep.trim();
    if (!t) return;
    setNewStep("");
    if (current) void step(() => addSubtask(current.id, t), "step");
    else setDraftSteps((s) => [...s, t]);
  }

  async function remove() {
    if (!current) return;
    setBusy("delete");
    try {
      await deleteTask(current.id);
      toast.success("Task deleted.");
      onSaved(null);
      onClose();
    } catch (err) {
      setError(errorMessage(err));
      setBusy(null);
    }
  }

  const steps = current ? current.subtasks : draftSteps.map((t, i) => ({ id: `draft-${i}`, title: t, done: false }));

  return (
    <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-lg">
      <DialogHeader>
        <DialogTitle>{current ? "Edit task" : "New task"}</DialogTitle>
        <DialogDescription>{current?.scheduled ? `Planned for ${current.scheduled}.` : "Tasks with an estimate are planned more accurately."}</DialogDescription>
      </DialogHeader>
      <form id="task-form" onSubmit={save} className="grid gap-3">
        <TextField id="task-title" label="Title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} autoFocus placeholder="What needs doing?" />
        <div className="grid grid-cols-2 gap-3">
          <TextField id="task-date" label="Due date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          <TextField id="task-time" label="Time (optional)" type="time" value={time} onChange={(e) => setTime(e.target.value)} />
        </div>
        <div className="grid grid-cols-3 gap-3">
          <SelectField id="task-priority" label="Priority" options={PRIORITIES} value={priority} onChange={(e) => setPriority(e.target.value as Priority)} />
          <TextField id="task-estimate" label="Estimate" value={estimate} onChange={(e) => setEstimate(e.target.value)} placeholder="45, 1h 30m" error={estimateBad ? "e.g. 45 or 1h 30m" : undefined} />
          <Field id="task-list" label="List">
            <Input id="task-list" list="task-lists" value={list} onChange={(e) => setList(e.target.value)} maxLength={60} placeholder="Work" />
            <datalist id="task-lists">{lists.map((l) => <option key={l} value={l} />)}</datalist>
          </Field>
        </div>
        <Field id="task-notes" label="Notes">
          <Textarea id="task-notes" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={2000} />
        </Field>
      </form>

      <section className="space-y-2 rounded-xl border p-3" aria-label="Steps">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold">Steps{steps.length ? <span className="ml-1 font-normal text-muted-foreground">({steps.filter((s) => s.done).length}/{steps.length})</span> : null}</h3>
          {current && current.status === "open" && (
            <Button type="button" variant="ghost" size="sm" disabled={!!busy} onClick={() => void step(() => breakDownTask(current.id), "ai")}>
              {busy === "ai" ? <Spinner label="Thinking" /> : <><Sparkles />Suggest steps</>}
            </Button>
          )}
        </div>
        {steps.length === 0 && <p className="text-xs text-muted-foreground">Split the task into small steps{current ? ", or let AI suggest some" : ""}.</p>}
        <ul className="space-y-1">
          {steps.map((s, i) => (
            <li key={s.id} className="group flex items-center gap-2">
              <input type="checkbox" id={`step-${s.id}`} checked={s.done} disabled={!current || !!busy} className="size-4 accent-[var(--gold)]"
                     onChange={(e) => current && void step(() => updateSubtask(current.id, s.id, { done: e.target.checked }), "step")} />
              <label htmlFor={`step-${s.id}`} className={cn("flex-1 text-sm", s.done && "text-muted-foreground line-through")}>{s.title}</label>
              <Button type="button" variant="ghost" size="icon-sm" className="opacity-60 hover:opacity-100" aria-label={`Remove step ${s.title}`} disabled={!!busy}
                      onClick={() => current ? void step(() => deleteSubtask(current.id, s.id), "step") : setDraftSteps((d) => d.filter((_, j) => j !== i))}>
                <X />
              </Button>
            </li>
          ))}
        </ul>
        <div className="flex gap-2">
          <Input value={newStep} onChange={(e) => setNewStep(e.target.value)} placeholder="Add a step" aria-label="New step" maxLength={200} className="h-8"
                 onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addStep(); } }} />
          <Button type="button" variant="outline" size="sm" onClick={addStep} disabled={!newStep.trim() || !!busy}><Plus />Add</Button>
        </div>
      </section>

      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <DialogFooter className="gap-2 sm:justify-between">
        {current ? <Button type="button" variant="ghost" className="text-destructive" disabled={!!busy} onClick={() => void remove()}><Trash2 />Delete</Button> : <span />}
        <div className="flex gap-2">
          <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="task-form" disabled={!!busy}>{busy === "save" ? <Spinner label="Saving" /> : current ? "Save" : "Add task"}</Button>
        </div>
      </DialogFooter>
    </DialogContent>
  );
}
