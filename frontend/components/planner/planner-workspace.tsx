"use client";

import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Bell, CalendarCheck, ListTodo, Plus } from "lucide-react";
import { RemindersView } from "@/components/planner/reminders-view";
import { TaskDialogContent } from "@/components/planner/task-dialog";
import { TasksView } from "@/components/planner/tasks-view";
import { TodayView } from "@/components/planner/today-view";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { useAsync } from "@/hooks/use-async";
import { todayIn } from "@/lib/calendar-dates";
import { cn } from "@/lib/utils";
import { listTaskLists } from "@/services/planner";
import { useAuthStore } from "@/stores/auth-store";
import type { Task } from "@/types/planner";

const TABS = [
  { id: "today", label: "Today", icon: CalendarCheck },
  { id: "tasks", label: "Tasks", icon: ListTodo },
  { id: "reminders", label: "Reminders", icon: Bell },
] as const;
type Tab = (typeof TABS)[number]["id"];

/** The Planner page: a time-blocked plan for the day, all tasks, and reminders. The tab lives in the URL (?tab=tasks). */
export function PlannerWorkspace() {
  const router = useRouter();
  const params = useSearchParams();
  const tab: Tab = (TABS.find((t) => t.id === params?.get("tab"))?.id ?? "today");
  const prefs = useAuthStore((s) => s.user?.preferences);
  const timeZone = prefs?.timezone ?? "UTC";
  const today = todayIn(timeZone);
  const [nonce, setNonce] = useState(0);
  const [editing, setEditing] = useState<{ task?: Task; defaults?: { date?: string; list?: string } } | null>(null);
  const lists = useAsync((signal) => listTaskLists(signal), [nonce]);
  const refresh = () => setNonce((n) => n + 1);

  return (
    <div className="mx-auto w-full max-w-6xl space-y-4 p-4 sm:p-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold">Planner</h1>
        <div role="tablist" aria-label="Planner sections" className="flex gap-1 border-b">
          {TABS.map(({ id, label, icon: Icon }) => (
            <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => router.replace(id === "today" ? "/planner" : `/planner?tab=${id}`)}
                    className={cn("-mb-px inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-sm font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
                      tab === id ? "border-gold text-foreground" : "border-transparent text-muted-foreground hover:text-foreground")}>
              <Icon className="size-4" aria-hidden />{label}
            </button>
          ))}
        </div>
        <Button className="ml-auto" size="sm" onClick={() => setEditing({ defaults: { date: tab === "today" ? today : undefined } })}><Plus />New task</Button>
      </div>

      {tab === "today" && (
        <TodayView timeZone={timeZone} today={today} dayStart={prefs?.planner_day_start ?? "09:00"} dayEnd={prefs?.planner_day_end ?? "18:00"}
                   nonce={nonce} onChanged={refresh} onOpen={(task) => setEditing({ task })} />
      )}
      {tab === "tasks" && (
        <TasksView timeZone={timeZone} today={today} lists={lists.data?.items ?? []} nonce={nonce} onChanged={refresh}
                   onOpen={(task, defaults) => setEditing(task ? { task } : { defaults })} />
      )}
      {tab === "reminders" && <RemindersView today={today} nonce={nonce} onChanged={refresh} />}

      <Dialog open={!!editing} onOpenChange={(o) => { if (!o) setEditing(null); }}>
        {editing && (
          <TaskDialogContent key={editing.task?.id ?? "new"} task={editing.task} timeZone={timeZone} lists={lists.data?.items ?? []} defaults={editing.defaults}
                             onSaved={(t) => { refresh(); if (!editing.task) setEditing(null); else if (t) setEditing({ task: t }); }} onClose={() => setEditing(null)} />
        )}
      </Dialog>
    </div>
  );
}
