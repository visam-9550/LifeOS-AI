"use client";

import { useState } from "react";
import { CalendarArrowUp, Plus, Search } from "lucide-react";
import { toast } from "sonner";
import { TaskRow } from "@/components/planner/task-row";
import { EmptyState, ErrorState, LoadingBlock, errorMessage } from "@/components/finance/ui-states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAsync } from "@/hooks/use-async";
import { useDebounce } from "@/hooks/use-debounce";
import { addDays } from "@/lib/calendar-dates";
import { GROUP_LABEL, groupTasks } from "@/lib/planner";
import { cn } from "@/lib/utils";
import { completeTask, createTask, listTasks, reopenTask, rescheduleTasks } from "@/services/planner";
import type { Task } from "@/types/planner";

const STATUSES = [{ id: "open", label: "To do" }, { id: "done", label: "Done" }, { id: "all", label: "All" }] as const;
type Status = (typeof STATUSES)[number]["id"];

export function TasksView({ timeZone, today, lists, nonce, onChanged, onOpen }: {
  timeZone: string; today: string; lists: string[]; nonce: number; onChanged: () => void; onOpen: (t: Task | null, defaults?: { date?: string; list?: string }) => void;
}) {
  const [status, setStatus] = useState<Status>("open");
  const [list, setList] = useState("");
  const [q, setQ] = useState("");
  const query = useDebounce(q, 300);
  const [quick, setQuick] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const tasks = useAsync((signal) => listTasks({ status, list, q: query }, signal), [status, list, query, nonce]);
  const groups = tasks.data ? groupTasks(tasks.data.items, today, timeZone) : [];
  const overdue = groups.find((g) => g.key === "overdue")?.items.length ?? 0;

  async function toggle(t: Task) {
    setBusy(t.id);
    try {
      await (t.status === "done" ? reopenTask(t.id) : completeTask(t.id));
      onChanged();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  async function add(e: React.FormEvent) {
    e.preventDefault();
    const title = quick.trim();
    if (!title) return;
    setBusy("add");
    try {
      await createTask({ title, list_name: list || null });
      setQuick("");
      onChanged();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function moveOverdue() {
    setBusy("move");
    try {
      const out = await rescheduleTasks("overdue", addDays(today, 1));
      toast.success(`Moved ${out.moved.length} overdue task${out.moved.length === 1 ? "" : "s"} to tomorrow.`);
      onChanged();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-4">
      <form onSubmit={add} className="flex gap-2">
        <Input value={quick} onChange={(e) => setQuick(e.target.value)} placeholder="Add a task and press Enter" aria-label="Quick add task" maxLength={200} />
        <Button type="submit" disabled={!quick.trim() || busy === "add"}><Plus />Add</Button>
        <Button type="button" variant="outline" onClick={() => onOpen(null, { list })}>Details…</Button>
      </form>

      <div className="flex flex-wrap items-center gap-2">
        <div role="tablist" aria-label="Show" className="flex rounded-lg border bg-card p-0.5 shadow-xs">
          {STATUSES.map((s) => (
            <button key={s.id} type="button" role="tab" aria-selected={status === s.id} onClick={() => setStatus(s.id)}
                    className={cn("rounded-md px-3 py-1 text-sm font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
                      status === s.id ? "bg-charcoal text-[#fafaf9] dark:bg-[#3f3f46]" : "text-muted-foreground hover:bg-muted hover:text-foreground")}>
              {s.label}
            </button>
          ))}
        </div>
        <select aria-label="List" value={list} onChange={(e) => setList(e.target.value)} className="h-9 rounded-lg border bg-card px-2 text-sm shadow-xs">
          <option value="">All lists</option>
          {lists.map((l) => <option key={l} value={l}>{l}</option>)}
        </select>
        <div className="relative min-w-40 flex-1">
          <Search className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-muted-foreground" aria-hidden />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search tasks" aria-label="Search tasks" className="pl-8" />
        </div>
        {overdue > 0 && status !== "done" && (
          <Button variant="secondary" size="sm" disabled={busy === "move"} onClick={() => void moveOverdue()}><CalendarArrowUp />Move {overdue} overdue to tomorrow</Button>
        )}
      </div>

      {tasks.error && !tasks.data && <ErrorState error={tasks.error} onRetry={tasks.reload} />}
      {!tasks.data && !tasks.error && <LoadingBlock lines={4} label="Loading tasks" />}
      {tasks.data && groups.length === 0 && (
        <EmptyState title={query || list ? "No tasks match." : status === "done" ? "Nothing finished yet." : "You're all clear."}
                    hint={status === "open" && !query ? "Add a task above, or ask the Assistant: “remind me to call mom tomorrow at 6”." : undefined} />
      )}
      {groups.map((g) => (
        <section key={g.key} aria-labelledby={`group-${g.key}`} className="space-y-1">
          <h3 id={`group-${g.key}`} className={cn("px-2 text-xs font-semibold uppercase tracking-wide", g.key === "overdue" ? "text-destructive" : "text-muted-foreground")}>
            {GROUP_LABEL[g.key]} <span className="font-normal">· {g.items.length}</span>
          </h3>
          <ul>{g.items.map((t) => <TaskRow key={t.id} task={t} busy={busy === t.id} onToggle={() => void toggle(t)} onOpen={() => onOpen(t)} />)}</ul>
        </section>
      ))}
    </div>
  );
}
