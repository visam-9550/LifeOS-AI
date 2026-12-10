"use client";

import { useState } from "react";
import { BellOff, BellPlus, Repeat, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { SelectField, TextField } from "@/components/finance/fields";
import { EmptyState, ErrorState, LoadingBlock, errorMessage } from "@/components/finance/ui-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useAsync } from "@/hooks/use-async";
import { addDays } from "@/lib/calendar-dates";
import { cancelReminder, createReminder, deleteReminder, listReminders } from "@/services/planner";
import type { Reminder, ReminderInput } from "@/types/planner";

const FREQUENCIES = [{ value: "once", label: "Once" }, { value: "daily", label: "Every day" }, { value: "weekly", label: "Every week" }, { value: "monthly", label: "Every month" }];
const WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"].map((d) => ({ value: d, label: d[0].toUpperCase() + d.slice(1) }));

function NewReminder({ today, onCreated }: { today: string; onCreated: () => void }) {
  const [message, setMessage] = useState("");
  const [frequency, setFrequency] = useState<Reminder["frequency"]>("once");
  const [date, setDate] = useState(addDays(today, 1));
  const [time, setTime] = useState("09:00");
  const [weekday, setWeekday] = useState("monday");
  const [dom, setDom] = useState("1");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!message.trim()) return setError("What should I remind you about?");
    const body: ReminderInput = { message: message.trim(), frequency };
    if (frequency === "once") body.remind_at = `${date}T${time}`;
    else body.at_time = time;
    if (frequency === "weekly") body.day = weekday;
    if (frequency === "monthly") body.day = dom;
    setBusy(true);
    setError(null);
    try {
      const r = await createReminder(body);
      toast.success(`Reminder set: ${r.schedule}`);
      setMessage("");
      onCreated();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="grid gap-3 rounded-2xl border bg-card p-4 shadow-xs sm:grid-cols-6" aria-label="New reminder">
      <div className="sm:col-span-6"><TextField id="rem-message" label="Remind me to" value={message} onChange={(e) => setMessage(e.target.value)} maxLength={300} placeholder="call mom" /></div>
      <div className="sm:col-span-2"><SelectField id="rem-frequency" label="Repeat" options={FREQUENCIES} value={frequency} onChange={(e) => setFrequency(e.target.value as Reminder["frequency"])} /></div>
      {frequency === "once" && <div className="sm:col-span-2"><TextField id="rem-date" label="Date" type="date" min={today} value={date} onChange={(e) => setDate(e.target.value)} /></div>}
      {frequency === "weekly" && <div className="sm:col-span-2"><SelectField id="rem-weekday" label="On" options={WEEKDAYS} value={weekday} onChange={(e) => setWeekday(e.target.value)} /></div>}
      {frequency === "monthly" && <div className="sm:col-span-2"><TextField id="rem-dom" label="Day of month" type="number" min={1} max={31} value={dom} onChange={(e) => setDom(e.target.value)} /></div>}
      <div className="sm:col-span-1"><TextField id="rem-time" label="Time" type="time" value={time} onChange={(e) => setTime(e.target.value)} /></div>
      <div className="flex items-end sm:col-span-1"><Button type="submit" disabled={busy} className="w-full"><BellPlus />Set</Button></div>
      {error && <p role="alert" className="text-sm text-destructive sm:col-span-6">{error}</p>}
    </form>
  );
}

export function RemindersView({ today, nonce, onChanged }: { today: string; nonce: number; onChanged: () => void }) {
  const [showAll, setShowAll] = useState(false);
  const list = useAsync((signal) => listReminders(showAll ? "all" : "active", signal), [showAll, nonce]);

  async function act(job: () => Promise<unknown>, done: string) {
    try {
      await job();
      toast.success(done);
      onChanged();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  return (
    <div className="space-y-4">
      <NewReminder today={today} onCreated={onChanged} />
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold">{showAll ? "All reminders" : "Active reminders"}</h2>
        <Button variant="ghost" size="sm" onClick={() => setShowAll((v) => !v)}>{showAll ? "Show active only" : "Show cancelled too"}</Button>
      </div>
      {list.error && !list.data && <ErrorState error={list.error} onRetry={list.reload} />}
      {!list.data && !list.error && <LoadingBlock lines={3} label="Loading reminders" />}
      {list.data && list.data.items.length === 0 && <EmptyState title="No reminders yet." hint="Set one above, or ask the Assistant: “remind me every Monday at 9 to review my goals”." />}
      <ul className="space-y-2">
        {list.data?.items.map((r) => (
          <li key={r.id} className="flex items-start gap-3 rounded-xl border bg-card p-3 shadow-xs">
            <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-gold/15 text-gold-ink" aria-hidden>{r.frequency === "once" ? <BellPlus className="size-4" /> : <Repeat className="size-4" />}</span>
            <div className="min-w-0 flex-1">
              <p className="font-medium">{r.message}</p>
              <p className="text-xs text-muted-foreground">{r.schedule}{r.next_run && r.frequency !== "once" ? ` · next ${r.next_run}` : ""}</p>
              {r.notice && <p className="mt-1 text-xs text-muted-foreground">{r.notice}</p>}
            </div>
            {r.status !== "active" && <Badge variant="pending">{r.status}</Badge>}
            {r.status === "active" && <Button variant="ghost" size="sm" onClick={() => void act(() => cancelReminder(r.id), "Reminder cancelled.")}><BellOff />Cancel</Button>}
            <Button variant="ghost" size="icon-sm" aria-label={`Delete reminder ${r.message}`} onClick={() => void act(() => deleteReminder(r.id), "Reminder deleted.")}><Trash2 /></Button>
          </li>
        ))}
      </ul>
    </div>
  );
}
