"use client";

import { useState } from "react";
import { History, Loader2, Pencil, Plus } from "lucide-react";
import { toast } from "sonner";
import { SelectField, TextField, ToolbarSelect } from "@/components/finance/fields";
import { Meter, type MeterLevel } from "@/components/finance/charts/meter";
import { EmptyState, ErrorState, LoadingBlock, Notes, SectionCard, errorMessage } from "@/components/finance/ui-states";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Switch } from "@/components/ui/switch";
import { useAsync } from "@/hooks/use-async";
import { isCurrencyCode, isValidAmount, parseThresholds } from "@/lib/finance-input";
import { dateLabel, formatMoney, signedPercent } from "@/lib/money";
import { budgetHistory, budgetStatus, createBudget, updateBudget } from "@/services/finance";
import type { BudgetStatus } from "@/types/finance";

const level = (b: BudgetStatus): MeterLevel => (b.over_budget ? "over" : b.alert_level === "warning" ? "warning" : "ok");

export function BudgetsTab() {
  const [period, setPeriod] = useState<"monthly" | "weekly">("monthly");
  const [showInactive, setShowInactive] = useState(false);
  const status = useAsync((s) => budgetStatus(period, showInactive, s), [period, showInactive]);
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<BudgetStatus | null>(null);
  const [historyFor, setHistoryFor] = useState<string | null>(null);
  const items = status.data?.items ?? [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">Budgets</h2>
        <div className="flex flex-wrap items-center gap-3">
          <ToolbarSelect label="Budget period" value={period} onChange={(e) => setPeriod(e.target.value as typeof period)} options={[{ value: "monthly", label: "Monthly" }, { value: "weekly", label: "Weekly" }]} />
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} />Show switched-off</label>
          <Button onClick={() => setCreating(true)}><Plus />New budget</Button>
        </div>
      </div>

      {status.error && <ErrorState error={status.error} onRetry={status.reload} />}
      {!status.data && status.loading && <LoadingBlock lines={3} label="Loading budgets" />}
      {status.data && items.length === 0 && (
        <EmptyState title={`No ${period} budgets yet`} hint="A budget is a spending limit for a category (or everything). It repeats every period." action={<Button onClick={() => setCreating(true)}><Plus />Create a budget</Button>} />
      )}

      {items.length > 0 && (
        <SectionCard title={`${period === "monthly" ? "Monthly" : "Weekly"} budgets`} description={`${dateLabel(items[0].period_start)} to ${dateLabel(items[0].period_end)}`}>
          <ul className="grid gap-6">
            {items.map((b) => (
              <li key={b.budget.id} className="space-y-2">
                <Meter label={`${b.budget.category}${b.budget.active ? "" : " (switched off)"} · ${b.budget.currency}`} percent={b.percent_used} level={b.budget.active ? level(b) : "ok"}
                       thresholds={b.budget.alert_thresholds}
                       figure={`${formatMoney(b.spent, b.budget.currency)} of ${formatMoney(b.budget.limit, b.budget.currency)} · ${formatMoney(b.remaining, b.budget.currency)} remaining`}
                       sub={b.transactions_counted === 0 ? "No transactions recorded in this period yet." : `${b.transactions_counted} transaction${b.transactions_counted === 1 ? "" : "s"} counted.`} />
                {b.warnings.map((w) => <p key={w} className="text-xs font-medium">{w}</p>)}
                {b.truncated && <p className="text-xs text-muted-foreground">More transactions exist than could be read, so the amount spent is at least this much.</p>}
                <div className="flex gap-2">
                  <Button variant="ghost" size="sm" onClick={() => setEditing(b)}><Pencil />Edit</Button>
                  <Button variant="ghost" size="sm" aria-expanded={historyFor === b.budget.id} onClick={() => setHistoryFor(historyFor === b.budget.id ? null : b.budget.id)}><History />History</Button>
                </div>
                {historyFor === b.budget.id && <BudgetHistoryPanel id={b.budget.id} currency={b.budget.currency} />}
              </li>
            ))}
          </ul>
        </SectionCard>
      )}
      {status.data && <Notes notes={[status.data.note]} />}

      {creating && <CreateBudget onClose={() => setCreating(false)} onSaved={status.reload} />}
      {editing && <EditBudget key={editing.budget.id} item={editing} onClose={() => setEditing(null)} onSaved={status.reload} />}
    </div>
  );
}

function BudgetHistoryPanel({ id, currency }: { id: string; currency: string }) {
  const history = useAsync((s) => budgetHistory(id, 6, s), [id]);
  if (history.error) return <ErrorState error={history.error} onRetry={history.reload} />;
  if (!history.data) return <LoadingBlock lines={2} label="Loading history" />;
  return (
    <div className="space-y-3 rounded-xl bg-muted/40 p-4" aria-label="Budget history by period">
      {history.data.periods.map((p) => (
        <Meter key={p.period_start} label={`${dateLabel(p.period_start)} – ${dateLabel(p.period_end)}`} percent={p.percent_used} level={p.over_budget ? "over" : "ok"}
               figure={`${formatMoney(p.spent, currency)} of ${formatMoney(p.limit, currency)}`}
               sub={[p.in_progress ? "In progress" : null, p.before_budget ? "Before this budget existed" : null,
                     p.transactions_counted === 0 ? "No transactions recorded" : signedPercent(p.change_vs_previous_percent) && `${signedPercent(p.change_vs_previous_percent)} vs the period before`]
                 .filter(Boolean).join(" · ") || undefined} />
      ))}
      <Notes notes={[history.data.note]} />
    </div>
  );
}

function CreateBudget({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const [category, setCategory] = useState("");
  const [amount, setAmount] = useState("");
  const [currency, setCurrency] = useState("INR");
  const [period, setPeriod] = useState<"monthly" | "weekly">("monthly");
  const [thresholds, setThresholds] = useState("80, 100");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const parsed = parseThresholds(thresholds);
    if (!category.trim()) return setError("Choose what the budget covers, e.g. groceries, or 'overall'.");
    if (!isValidAmount(amount)) return setError("Enter a limit such as 5000 or 5000.50.");
    if (!isCurrencyCode(currency)) return setError("Use a 3-letter currency code such as INR.");
    if (!parsed) return setError("Warning levels are 1 to 5 percentages between 1 and 200, e.g. 80, 100.");
    setSaving(true);
    setError(null);
    try {
      await createBudget({ category: category.trim(), amount: amount.trim(), currency: currency.toUpperCase(), period, alert_thresholds: parsed });
      toast.success("Budget created");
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
          <DialogHeader><DialogTitle>New budget</DialogTitle><DialogDescription>A spending limit for one category, or &quot;overall&quot; for everything. It repeats every period.</DialogDescription></DialogHeader>
          <TextField id="b-category" label="Category" placeholder="groceries" value={category} onChange={(e) => setCategory(e.target.value)} />
          <div className="grid grid-cols-2 gap-3">
            <TextField id="b-amount" label="Limit" inputMode="decimal" placeholder="5000" value={amount} onChange={(e) => setAmount(e.target.value)} />
            <TextField id="b-currency" label="Currency" maxLength={3} value={currency} onChange={(e) => setCurrency(e.target.value)} />
          </div>
          <SelectField id="b-period" label="Period" value={period} onChange={(e) => setPeriod(e.target.value as typeof period)} options={[{ value: "monthly", label: "Monthly" }, { value: "weekly", label: "Weekly" }]} />
          <TextField id="b-thresholds" label="Warn me at (% used)" hint="Up to five levels, e.g. 80, 100" value={thresholds} onChange={(e) => setThresholds(e.target.value)} />
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <DialogFooter><Button type="button" variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" disabled={saving}>{saving && <Loader2 className="animate-spin" />}Create</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function EditBudget({ item, onClose, onSaved }: { item: BudgetStatus; onClose: () => void; onSaved: () => void }) {
  const b = item.budget;
  const [amount, setAmount] = useState(b.limit);
  const [thresholds, setThresholds] = useState(b.alert_thresholds.join(", "));
  const [active, setActive] = useState(b.active);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const parsed = parseThresholds(thresholds);
    if (!isValidAmount(amount)) return setError("Enter a limit such as 5000 or 5000.50.");
    if (!parsed) return setError("Warning levels are 1 to 5 percentages between 1 and 200, e.g. 80, 100.");
    const patch = { ...(amount !== b.limit && { amount }), ...(parsed.join() !== b.alert_thresholds.join() && { alert_thresholds: parsed }), ...(active !== b.active && { active }) };
    if (Object.keys(patch).length === 0) return onClose();
    setSaving(true);
    setError(null);
    try {
      await updateBudget(b.id, patch);
      toast.success("Budget updated");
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
          <DialogHeader><DialogTitle>Edit {b.category} budget</DialogTitle><DialogDescription>Category, currency and period can&apos;t change: create a new budget for those.</DialogDescription></DialogHeader>
          <TextField id="eb-amount" label={`Limit (${b.currency})`} inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
          <TextField id="eb-thresholds" label="Warn me at (% used)" value={thresholds} onChange={(e) => setThresholds(e.target.value)} />
          <label className="flex items-center gap-3 text-sm"><Switch checked={active} onCheckedChange={setActive} aria-label="Budget is active" />{active ? "Active" : "Switched off: kept, but ignored and silent"}</label>
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <DialogFooter><Button type="button" variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" disabled={saving}>{saving && <Loader2 className="animate-spin" />}Save</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
