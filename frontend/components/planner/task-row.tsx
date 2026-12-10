"use client";

import { CalendarClock, Clock, ListChecks, RotateCcw } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { minutesLabel, stepProgress } from "@/lib/planner";
import { cn } from "@/lib/utils";
import type { Task } from "@/types/planner";

const PRIORITY_DOT = { high: "bg-destructive", medium: "bg-gold", low: "bg-muted-foreground/40" } as const;

/** One task: a round checkbox that completes (or reopens) it, the title, and what matters at a glance. Clicking the row opens the editor. */
export function TaskRow({ task, onToggle, onOpen, busy }: { task: Task; onToggle: () => void; onOpen: () => void; busy?: boolean }) {
  const done = task.status === "done";
  const steps = stepProgress(task);
  return (
    <li className="group flex items-start gap-3 rounded-lg px-2 py-2 transition-colors hover:bg-accent/60">
      <button type="button" role="checkbox" aria-checked={done} disabled={busy} onClick={onToggle}
              aria-label={done ? `Mark “${task.title}” as not done` : `Mark “${task.title}” as done`}
              className={cn("mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full border-2 outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50",
                done ? "border-gold bg-gold text-charcoal" : "border-muted-foreground/40 hover:border-gold")}>
        {done && <svg viewBox="0 0 12 12" className="size-3" aria-hidden><path d="M2.5 6.5l2.2 2.2L9.5 3.8" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>}
      </button>
      <button type="button" onClick={onOpen} className="min-w-0 flex-1 rounded text-left outline-none focus-visible:ring-2 focus-visible:ring-ring">
        <span className="flex items-center gap-2">
          <span className={cn("size-1.5 shrink-0 rounded-full", PRIORITY_DOT[task.priority])} title={`${task.priority} priority`} aria-hidden />
          <span className={cn("truncate text-sm font-medium", done && "text-muted-foreground line-through")}>{task.title}</span>
        </span>
        <span className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 pl-3.5 text-xs text-muted-foreground">
          {task.due && <span className={cn("inline-flex items-center gap-1", task.overdue && !done && "font-medium text-destructive")}><CalendarClock className="size-3" aria-hidden />{task.overdue && !done ? `Overdue · ${task.due}` : task.due}</span>}
          {task.scheduled && !done && <span className="inline-flex items-center gap-1 text-gold-ink"><Clock className="size-3" aria-hidden />Planned {task.scheduled.split(", ")[1]}</span>}
          {task.estimate_minutes ? <span>{minutesLabel(task.estimate_minutes)}</span> : null}
          {steps && <span className="inline-flex items-center gap-1"><ListChecks className="size-3" aria-hidden />{steps}</span>}
          {task.list_name && <Badge variant="pending" className="px-1.5 py-0 text-[10px]">{task.list_name}</Badge>}
          {task.priority === "high" && !done && <Badge variant="danger" className="px-1.5 py-0 text-[10px]">High</Badge>}
          {done && <span className="inline-flex items-center gap-1 opacity-0 group-hover:opacity-100"><RotateCcw className="size-3" aria-hidden />Tick to reopen</span>}
        </span>
      </button>
    </li>
  );
}
