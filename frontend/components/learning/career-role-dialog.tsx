"use client";

import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { TextField } from "@/components/finance/fields";
import { errorMessage } from "@/components/finance/ui-states";
import { saveCustomRole } from "@/services/learning-mentor";
import type { Role } from "@/types/learning-mentor";

interface Row { name: string; level: string; weight: string; aliases: string }
const LEVELS = ["beginner", "intermediate", "advanced"];
const blank = (): Row => ({ name: "", level: "intermediate", weight: "3", aliases: "" });

export function RoleDialog({ role, onSaved, onClose }: { role: Role | null; onSaved: (name: string) => void; onClose: () => void }) {
  const [name, setName] = useState(role?.name ?? "");
  const [rows, setRows] = useState<Row[]>(role ? role.requirements.map((r) => ({ name: r.name, level: r.level, weight: String(r.weight), aliases: (r.aliases ?? []).join(", ") })) : [blank()]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const set = (i: number, patch: Partial<Row>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const clean = rows.filter((r) => r.name.trim());
    if (name.trim().length < 2) return setError("Give the role a name of at least 2 characters.");
    if (clean.length === 0) return setError("Add at least one requirement.");
    const weights = clean.map((r) => Number(r.weight));
    if (weights.some((w) => !Number.isInteger(w) || w < 1 || w > 5)) return setError("Weights are whole numbers from 1 to 5.");
    setBusy(true);
    setError(null);
    try {
      await saveCustomRole({
        name: name.trim(),
        requirements: clean.map((r, i) => ({ name: r.name.trim(), level: r.level, weight: weights[i], aliases: r.aliases.split(",").map((a) => a.trim()).filter(Boolean) })),
      });
      toast.success("Role saved.");
      onSaved(name.trim());
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <form onSubmit={(e) => void submit(e)} className="space-y-4">
          <DialogHeader>
            <DialogTitle>{role ? `Edit ${role.name}` : "Custom role"}</DialogTitle>
            <DialogDescription>Define the skills a role needs. Your alignment is measured against this list.</DialogDescription>
          </DialogHeader>
          <TextField id="role-name" label="Role name" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} disabled={!!role} />
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">Requirements (up to 20)</legend>
            {rows.map((r, i) => (
              <div key={i} className="grid grid-cols-2 gap-2 sm:grid-cols-[1fr_8rem_4rem_1fr_auto]">
                <Input aria-label={`Requirement ${i + 1} name`} placeholder="Skill" value={r.name} maxLength={60} onChange={(e) => set(i, { name: e.target.value })} />
                <select aria-label={`Requirement ${i + 1} level`} value={r.level} onChange={(e) => set(i, { level: e.target.value })} className="h-10 rounded-lg border border-input bg-transparent px-2 text-sm">
                  {LEVELS.map((l) => <option key={l} value={l}>{l}</option>)}
                </select>
                <Input aria-label={`Requirement ${i + 1} weight (1-5)`} type="number" min={1} max={5} value={r.weight} onChange={(e) => set(i, { weight: e.target.value })} />
                <Input aria-label={`Requirement ${i + 1} aliases, comma separated`} placeholder="Aliases (optional)" value={r.aliases} onChange={(e) => set(i, { aliases: e.target.value })} />
                <Button type="button" variant="ghost" size="icon" aria-label={`Remove requirement ${i + 1}`} disabled={rows.length === 1} onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))}><Trash2 /></Button>
              </div>
            ))}
            <Button type="button" variant="outline" size="sm" disabled={rows.length >= 20} onClick={() => setRows((rs) => [...rs, blank()])}><Plus />Add requirement</Button>
          </fieldset>
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" disabled={busy} onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={busy}>Save role</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
