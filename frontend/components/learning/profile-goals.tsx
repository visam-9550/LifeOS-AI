"use client";

import { useState } from "react";
import { Loader2, Pencil, Plus } from "lucide-react";
import { toast } from "sonner";
import { SelectField, TextField } from "@/components/finance/fields";
import { EmptyState, ErrorState, LoadingBlock, SectionCard, errorMessage } from "@/components/finance/ui-states";
import { LEVEL_OPTIONS } from "@/components/learning/profile-setup";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { useAsync } from "@/hooks/use-async";
import { levelLabel } from "@/lib/learning-format";
import { goalDiff, goalInput, goalToForm, validateGoal, type GoalFormValues } from "@/lib/learning-profile-input";
import { dateLabel } from "@/lib/money";
import { createGoal, listGoals, updateGoal } from "@/services/learning";
import type { Goal, GoalStatus } from "@/types/learning";

const PRIORITY_OPTIONS = [{ value: "", label: "Not set" }, { value: "low", label: "Low" }, { value: "medium", label: "Medium" }, { value: "high", label: "High" }];

export function ProfileGoals() {
  const goals = useAsync((s) => listGoals(s), []);
  const [showAll, setShowAll] = useState(false);
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<Goal | null>(null);
  const items = (goals.data?.items ?? []).filter((g) => showAll || g.status === "active");

  async function setStatus(g: Goal, status: GoalStatus) {
    try {
      await updateGoal(g.id, { status });
      toast.success(status === "completed" ? "Goal marked complete" : status === "archived" ? "Goal archived" : "Goal reopened");
      goals.reload();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  return (
    <SectionCard title="Learning goals" description="What you want to learn. Roadmaps are built from these."
                 actions={<div className="flex items-center gap-3">
                   <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} />Show completed and archived</label>
                   <Button size="sm" onClick={() => setCreating(true)}><Plus />New goal</Button></div>}>
      {goals.error && <ErrorState error={goals.error} onRetry={goals.reload} />}
      {!goals.data && goals.loading && <LoadingBlock lines={2} label="Loading goals" />}
      {goals.data && items.length === 0 && <EmptyState title={showAll ? "No goals yet" : "No active goals"} hint="Create a goal, then build a roadmap for it." action={<Button size="sm" onClick={() => setCreating(true)}><Plus />Create a goal</Button>} />}
      <ul className="grid gap-3 md:grid-cols-2">
        {items.map((g) => (
          <li key={g.id} className="space-y-2 rounded-xl border p-4 text-sm bg-card shadow-xs">
            <div className="flex items-start justify-between gap-2">
              <h3 className="font-semibold">{g.topic}</h3>
              <Badge variant={g.status === "active" ? "secondary" : "outline"}>{g.status}</Badge>
            </div>
            <p className="flex flex-wrap gap-1.5">
              {g.level && <Badge variant="outline">{levelLabel(g.level)}</Badge>}
              {g.priority && <Badge variant="outline">{g.priority} priority</Badge>}
              {g.target_role && <Badge variant="outline">{g.target_role}</Badge>}
            </p>
            <p className="text-muted-foreground">
              {g.target_date ? `Target ${dateLabel(g.target_date)}` : "No target date"}{g.hours_per_week ? ` · ${g.hours_per_week} h/week` : ""}
            </p>
            {g.skills.length > 0 && <p className="text-muted-foreground">Skills: {g.skills.join(", ")}</p>}
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="outline" aria-label={`Edit goal ${g.topic}`} onClick={() => setEditing(g)}><Pencil />Edit</Button>
              {g.status === "active" && <Button size="sm" variant="ghost" aria-label={`Complete goal ${g.topic}`} onClick={() => void setStatus(g, "completed")}>Complete</Button>}
              {g.status === "active" && <Button size="sm" variant="ghost" aria-label={`Archive goal ${g.topic}`} onClick={() => void setStatus(g, "archived")}>Archive</Button>}
              {g.status !== "active" && <Button size="sm" variant="ghost" aria-label={`Reopen goal ${g.topic}`} onClick={() => void setStatus(g, "active")}>Reopen</Button>}
            </div>
          </li>
        ))}
      </ul>
      {creating && <GoalForm onClose={() => setCreating(false)} onSaved={goals.reload} />}
      {editing && <GoalForm key={editing.id} goal={editing} onClose={() => setEditing(null)} onSaved={goals.reload} />}
    </SectionCard>
  );
}

function GoalForm({ goal, onClose, onSaved }: { goal?: Goal; onClose: () => void; onSaved: () => void }) {
  const [v, setV] = useState<GoalFormValues>(goalToForm(goal));
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const set = (k: keyof GoalFormValues) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setV((x) => ({ ...x, [k]: e.target.value }));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const problem = validateGoal(v);
    if (problem) return setError(problem);
    setSaving(true);
    setError(null);
    try {
      if (goal) {
        const patch = goalDiff(goal, v);
        if (Object.keys(patch).length) await updateGoal(goal.id, patch);
        toast.success("Goal updated");
      } else {
        await createGoal(goalInput(v));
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
          <DialogHeader><DialogTitle>{goal ? "Edit goal" : "New learning goal"}</DialogTitle><DialogDescription>Only the topic is required.</DialogDescription></DialogHeader>
          <TextField id="lg-topic" label="Topic" maxLength={120} value={v.topic} onChange={set("topic")} />
          <div className="grid grid-cols-2 gap-3">
            <SelectField id="lg-level" label="Level" options={LEVEL_OPTIONS} value={v.level} onChange={set("level")} />
            <SelectField id="lg-priority" label="Priority" options={PRIORITY_OPTIONS} value={v.priority} onChange={set("priority")} />
            <TextField id="lg-date" label="Target date" type="date" value={v.target_date} onChange={set("target_date")} />
            <TextField id="lg-hours" label="Hours per week" inputMode="numeric" value={v.hours_per_week} onChange={set("hours_per_week")} />
          </div>
          <TextField id="lg-role" label="Target role (optional)" maxLength={80} value={v.target_role} onChange={set("target_role")} />
          <TextField id="lg-skills" label="Skills this goal develops" hint="Separate with commas." value={v.skills} onChange={set("skills")} />
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <DialogFooter><Button type="button" variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" disabled={saving}>{saving && <Loader2 className="animate-spin" />}{goal ? "Save" : "Create"}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
