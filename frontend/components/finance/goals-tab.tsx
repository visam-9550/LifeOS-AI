"use client";

import { useState } from "react";
import { Loader2, PiggyBank, Pencil, Plus } from "lucide-react";
import { toast } from "sonner";
import { TextField } from "@/components/finance/fields";
import { Meter } from "@/components/finance/charts/meter";
import { EmptyState, ErrorState, LoadingBlock, Notes, errorMessage } from "@/components/finance/ui-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { useAsync } from "@/hooks/use-async";
import { blankToUndefined, isCurrencyCode, isValidAmount, isValidAmountOrZero } from "@/lib/finance-input";
import { dateLabel, formatMoney } from "@/lib/money";
import { addContribution, createGoal, listGoals, updateGoal } from "@/services/finance";
import type { GoalPatch, SavingsGoal } from "@/types/finance";

export function GoalsTab() {
  const [showAll, setShowAll] = useState(false);
  const goals = useAsync((s) => listGoals(showAll, s), [showAll]);
  const [creating, setCreating] = useState(false);
  const [contributing, setContributing] = useState<SavingsGoal | null>(null);
  const [editing, setEditing] = useState<SavingsGoal | null>(null);
  const items = goals.data?.items ?? [];

  async function setStatus(goal: SavingsGoal, status: SavingsGoal["status"]) {
    try {
      await updateGoal(goal.id, { status });
      toast.success(status === "completed" ? "Marked complete" : status === "cancelled" ? "Goal cancelled" : "Goal reopened");
      goals.reload();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">Savings goals</h2>
        <div className="flex items-center gap-3">
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} />Show completed</label>
          <Button onClick={() => setCreating(true)}><Plus />New goal</Button>
        </div>
      </div>

      {goals.error && <ErrorState error={goals.error} onRetry={goals.reload} />}
      {!goals.data && goals.loading && <LoadingBlock lines={3} label="Loading goals" />}
      {goals.data && items.length === 0 && <EmptyState title="No savings goals yet" hint="Set a target and record what you put aside. Goals only track progress: no money moves." action={<Button onClick={() => setCreating(true)}><Plus />Create a goal</Button>} />}

      <ul className="grid gap-4 md:grid-cols-2">
        {items.map((g) => (
          <li key={g.id} className="space-y-3 rounded-2xl border bg-card p-5 shadow-xs">
            <div className="flex items-start justify-between gap-2">
              <h3 className="flex items-center gap-2 font-semibold"><PiggyBank className="size-4 text-muted-foreground" aria-hidden />{g.name}</h3>
              {g.status !== "active" && <Badge variant={g.status === "completed" ? "accent" : "outline"}>{g.status}</Badge>}
            </div>
            <Meter label={g.name} percent={g.percent} level={g.status === "completed" ? "done" : "ok"}
                   figure={`${formatMoney(g.saved, g.currency)} of ${formatMoney(g.target, g.currency)} · ${formatMoney(g.remaining, g.currency)} to go`}
                   sub={g.target_date ? `Target date ${dateLabel(g.target_date)}${g.days_left !== null && g.days_left > 0 ? ` (${g.days_left} days left)` : ""}` : undefined} />
            {g.status === "active" && (
              <div className="space-y-1 text-sm">
                {g.monthly_needed && <p>About <strong>{formatMoney(g.monthly_needed, g.currency)}</strong> a month reaches it by {dateLabel(g.target_date)}.</p>}
                {g.on_track !== null && <p className="text-muted-foreground">{g.on_track ? "On track: recent contributions cover that." : `Behind: recent contributions average ${formatMoney(g.recent_monthly_average ?? "0", g.currency)} a month.`}</p>}
                {g.notes.map((n) => <p key={n} className="text-xs text-muted-foreground">{n}</p>)}
              </div>
            )}
            <div className="flex flex-wrap gap-2">
              {g.status === "active" && <Button size="sm" onClick={() => setContributing(g)}><Plus />Add contribution</Button>}
              <Button size="sm" variant="outline" onClick={() => setEditing(g)}><Pencil />Edit</Button>
              {g.status === "active" && <Button size="sm" variant="ghost" onClick={() => void setStatus(g, "completed")}>Mark complete</Button>}
              {g.status === "active" && <Button size="sm" variant="ghost" onClick={() => void setStatus(g, "cancelled")}>Cancel</Button>}
              {g.status === "cancelled" && <Button size="sm" variant="ghost" onClick={() => void setStatus(g, "active")}>Reopen</Button>}
            </div>
          </li>
        ))}
      </ul>
      {goals.data && <Notes notes={[goals.data.note]} />}

      {creating && <GoalForm onClose={() => setCreating(false)} onSaved={goals.reload} />}
      {editing && <GoalForm key={editing.id} goal={editing} onClose={() => setEditing(null)} onSaved={goals.reload} />}
      {contributing && <ContributionForm key={contributing.id} goal={contributing} onClose={() => setContributing(null)} onSaved={goals.reload} />}
    </div>
  );
}

function GoalForm({ goal, onClose, onSaved }: { goal?: SavingsGoal; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(goal?.name ?? "");
  const [target, setTarget] = useState(goal?.target ?? "");
  const [currency, setCurrency] = useState(goal?.currency ?? "INR");
  const [date, setDate] = useState(goal?.target_date ?? "");
  const [saved, setSaved] = useState("0");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError("Give the goal a name.");
    if (!isValidAmount(target)) return setError("Enter a target such as 60000 or 60000.50.");
    if (!goal && !isCurrencyCode(currency)) return setError("Use a 3-letter currency code such as INR.");
    if (!goal && !isValidAmountOrZero(saved)) return setError("Enter what you already saved, such as 0 or 1500.");
    setSaving(true);
    setError(null);
    try {
      if (goal) {
        const patch: GoalPatch = {};
        if (name.trim() !== goal.name) patch.name = name.trim();
        if (target !== goal.target) patch.target_amount = target;
        if (date && date !== goal.target_date) patch.target_date = date;
        if (!date && goal.target_date) patch.clear_target_date = true;
        if (Object.keys(patch).length) await updateGoal(goal.id, patch);
        toast.success("Goal updated");
      } else {
        await createGoal({ name: name.trim(), target_amount: target.trim(), currency: currency.toUpperCase(), target_date: blankToUndefined(date), saved_amount: saved.trim() });
        toast.success("Goal created");
      }
      onSaved();
      onClose();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <form onSubmit={submit} className="grid gap-4" noValidate>
          <DialogHeader><DialogTitle>{goal ? "Edit goal" : "New savings goal"}</DialogTitle><DialogDescription>Tracking only: recording progress here never moves money.</DialogDescription></DialogHeader>
          <TextField id="g-name" label="Name" value={name} onChange={(e) => setName(e.target.value)} />
          <div className="grid grid-cols-2 gap-3">
            <TextField id="g-target" label="Target amount" inputMode="decimal" value={target} onChange={(e) => setTarget(e.target.value)} />
            <TextField id="g-currency" label="Currency" maxLength={3} disabled={Boolean(goal)} value={currency} onChange={(e) => setCurrency(e.target.value)} />
          </div>
          <TextField id="g-date" label="Target date (optional)" type="date" hint="With a date you get a monthly estimate." value={date} onChange={(e) => setDate(e.target.value)} />
          {!goal && <TextField id="g-saved" label="Already saved" inputMode="decimal" value={saved} onChange={(e) => setSaved(e.target.value)} />}
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <DialogFooter><Button type="button" variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" disabled={saving}>{saving && <Loader2 className="animate-spin" />}{goal ? "Save" : "Create"}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function ContributionForm({ goal, onClose, onSaved }: { goal: SavingsGoal; onClose: () => void; onSaved: () => void }) {
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!isValidAmount(amount)) return setError("Enter an amount such as 500 or 500.50.");
    setSaving(true);
    setError(null);
    try {
      const updated = await addContribution(goal.id, { amount: amount.trim(), date: blankToUndefined(date), note: blankToUndefined(note) });
      toast.success(updated.status === "completed" ? "Goal reached!" : "Contribution recorded");
      onSaved();
      onClose();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <form onSubmit={submit} className="grid gap-4" noValidate>
          <DialogHeader><DialogTitle>Add to “{goal.name}”</DialogTitle><DialogDescription>Record money you set aside ({goal.currency}). This only updates your progress: nothing is transferred.</DialogDescription></DialogHeader>
          <TextField id="c-amount" label="Amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
          <TextField id="c-date" label="Date (optional)" type="date" hint="Leave empty for today." value={date} onChange={(e) => setDate(e.target.value)} />
          <TextField id="c-note" label="Note (optional)" value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} />
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <DialogFooter><Button type="button" variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" disabled={saving}>{saving && <Loader2 className="animate-spin" />}Record</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
