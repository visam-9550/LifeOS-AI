"use client";

import { useState } from "react";
import { BadgeCheck, Pencil, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { SelectField } from "@/components/finance/fields";
import { EmptyState, ErrorState, errorMessage, LoadingBlock, Notes, SectionCard } from "@/components/finance/ui-states";
import { AlignmentCard, HistoryChart } from "@/components/learning/career-alignment";
import { JobPanel, ResumePanel } from "@/components/learning/career-analysis";
import { RoleDialog } from "@/components/learning/career-role-dialog";
import { ConfirmDialog } from "@/components/learning/mentor-shared";
import { useAsync } from "@/hooks/use-async";
import { createCareerGoals, deleteCustomRole, getAlignment, getCareerRoadmap, listRoles } from "@/services/learning-mentor";

const MAX_GOALS = 10;

function Roadmap({ role }: { role: string }) {
  const rm = useAsync((s) => getCareerRoadmap(role, s), [role]);
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);

  async function create() {
    setBusy(true);
    try {
      const made = await createCareerGoals(role, picked);
      toast.success(made.length ? `Created ${made.length} learning goal${made.length === 1 ? "" : "s"}.` : "Those goals already exist.");
      setPicked([]);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  if (rm.loading && !rm.data) return <LoadingBlock label="Loading career roadmap" />;
  if (rm.error) return <ErrorState error={rm.error} onRetry={rm.reload} />;
  if (!rm.data) return null;
  const steps = rm.data.steps;
  return (
    <>
      <SectionCard title="Alignment over time" description="Each time you view your alignment, a snapshot is saved.">
        <HistoryChart history={rm.data.history} />
      </SectionCard>
      <SectionCard title="Career roadmap" description="Learn: raise a skill to the needed level. Verify: you list the skill but no assessment has confirmed it yet."
                   actions={<Button type="button" size="sm" disabled={busy || picked.length === 0} onClick={() => void create()}><Plus />Create learning goals{picked.length ? ` (${picked.length})` : ""}</Button>}>
        {steps.length === 0 ? <EmptyState title="Nothing left to do for this role" hint="Every requirement is verified at the needed level." /> : (
          <ul className="space-y-2">{steps.map((s) => {
            const on = picked.includes(s.requirement);
            const id = `step-${s.requirement}`;
            return (
              <li key={s.requirement} className="flex gap-3 rounded-lg border p-3 text-sm">
                <input id={id} type="checkbox" checked={on} disabled={!on && picked.length >= MAX_GOALS} onChange={() => setPicked((p) => (on ? p.filter((x) => x !== s.requirement) : [...p, s.requirement]))} className="mt-1" />
                <label htmlFor={id} className="flex-1 space-y-0.5">
                  <span className="flex flex-wrap items-center gap-2 font-medium">{s.requirement}
                    <span className="rounded-full border px-2 py-0.5 text-xs font-medium">{s.action === "verify" ? "Verify" : "Learn"}</span></span>
                  <span className="block text-xs text-muted-foreground">{s.from_level ?? "no level recorded"} → {s.to_level}</span>
                  <span className="block text-muted-foreground">{s.why}</span>
                </label>
              </li>
            );
          })}</ul>
        )}
        <Notes notes={[rm.data.disclaimer, `Choose up to ${MAX_GOALS} steps. Skills that already have a learning goal are not duplicated.`]} />
      </SectionCard>
    </>
  );
}

export function CareerTab() {
  const roles = useAsync((s) => listRoles(s), []);
  const [chosen, setChosen] = useState<string>("");
  const [editing, setEditing] = useState<"new" | "edit" | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const list = roles.data ?? [];
  const role = list.find((r) => r.name === chosen) ?? list[0];
  const name = role?.name ?? "";
  const alignment = useAsync((s) => (name ? getAlignment(name, s) : Promise.resolve(null)), [name]);

  async function remove() {
    if (!role) return;
    setDeleting(true);
    try {
      await deleteCustomRole(role.name);
      toast.success("Custom role deleted.");
      setConfirmDelete(false);
      setChosen("");
      roles.reload();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setDeleting(false);
    }
  }

  if (roles.loading && !roles.data) return <LoadingBlock label="Loading roles" />;
  if (roles.error) return <ErrorState error={roles.error} onRetry={roles.reload} />;

  return (
    <div className="space-y-6">
      <SectionCard title="Career roadmap" description="See how your recorded skills line up with a role. This is an estimate for planning your learning, not a prediction about hiring, pay or placement.">
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-56">
            <SelectField id="career-role" label="Role" value={name} onChange={(e) => setChosen(e.target.value)} options={list.map((r) => ({ value: r.name, label: r.custom ? `${r.name} (custom)` : r.name }))} />
          </div>
          <Button type="button" variant="outline" onClick={() => setEditing("new")}><Plus />Custom role</Button>
          {role?.custom && <>
            <Button type="button" variant="outline" onClick={() => setEditing("edit")}><Pencil />Edit</Button>
            <Button type="button" variant="outline" onClick={() => setConfirmDelete(true)}><Trash2 />Delete</Button>
          </>}
        </div>
        {list.length === 0 && <EmptyState title="No roles available" hint="Create a custom role to get started." />}
      </SectionCard>

      {role && (
        <>
          {alignment.loading && !alignment.data ? <LoadingBlock label="Loading alignment" /> : alignment.error ? <ErrorState error={alignment.error} onRetry={alignment.reload} />
            : alignment.data ? <AlignmentCard data={alignment.data} /> : null}
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><BadgeCheck className="size-3.5" aria-hidden />Only skills confirmed by an assessment count as verified.</p>
          <Roadmap role={name} />
          <ResumePanel role={name} />
          <JobPanel role={name} />
        </>
      )}

      {editing && <RoleDialog role={editing === "edit" ? role ?? null : null} onClose={() => setEditing(null)} onSaved={(n) => { setEditing(null); setChosen(n); roles.reload(); alignment.reload(); }} />}
      {confirmDelete && role && <ConfirmDialog title={`Delete ${role.name}?`} description="This removes your custom role definition. Your skills and goals are not affected." confirmLabel="Delete role" busy={deleting} onConfirm={() => void remove()} onClose={() => setConfirmDelete(false)} />}
    </div>
  );
}
