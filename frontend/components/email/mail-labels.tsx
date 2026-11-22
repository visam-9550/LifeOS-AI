"use client";

import { AlertOctagon, CalendarClock, ListChecks } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { Classified } from "@/types/email";

const pretty = (s: string) => s.replace(/_/g, " ");

/** Labels the model gave a message (priority, category, action required, deadline, suspicious). Always text, never colour alone. */
export function ClassBadges({ item }: { item: Classified }) {
  return (
    <span className="flex flex-wrap items-center gap-1.5">
      <Badge variant={item.priority === "high" || item.priority === "urgent" ? "default" : "secondary"}>Priority: {pretty(item.priority)}</Badge>
      <Badge variant="outline" className="capitalize">{pretty(item.category)}</Badge>
      {item.action_required && <Badge variant="accent"><ListChecks className="size-3" aria-hidden />Action required</Badge>}
      {item.deadline_text && <Badge variant="outline"><CalendarClock className="size-3" aria-hidden />Deadline: {item.deadline_text}</Badge>}
      {item.suspicious && <Badge variant="outline" className="border-destructive/50 text-destructive"><AlertOctagon className="size-3" aria-hidden />Possibly suspicious</Badge>}
    </span>
  );
}
