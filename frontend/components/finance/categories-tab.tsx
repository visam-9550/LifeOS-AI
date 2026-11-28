"use client";

import { useState } from "react";
import { Loader2, Pencil, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { SelectField, TextField } from "@/components/finance/fields";
import { EmptyState, ErrorState, LoadingBlock, Notes, SectionCard, errorMessage } from "@/components/finance/ui-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { useAsync } from "@/hooks/use-async";
import { createCategory, deleteCategory, deleteRule, listCategories, listRules, renameCategory } from "@/services/finance";
import type { CategoryItem } from "@/types/finance";

export function CategoriesTab() {
  const cats = useAsync((s) => listCategories(s), []);
  const rules = useAsync((s) => listRules(s), []);
  const [creating, setCreating] = useState(false);
  const [renaming, setRenaming] = useState<{ slug: string; name: string } | null>(null);
  const [removing, setRemoving] = useState<{ slug: string; name: string } | null>(null);
  const items = cats.data?.items ?? [];

  async function removeRule(id: string) {
    try {
      await deleteRule(id);
      toast.success("Rule removed");
      rules.reload();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  return (
    <div className="space-y-6">
      <SectionCard title="Categories" description="Built-in categories plus your own. Rename or remove only the ones you created."
                   actions={<Button onClick={() => setCreating(true)}><Plus />New category</Button>}>
        {cats.error && <ErrorState error={cats.error} onRetry={cats.reload} />}
        {!cats.data && cats.loading && <LoadingBlock lines={4} label="Loading categories" />}
        <ul className="grid gap-3 md:grid-cols-2">
          {items.map((c) => (
            <li key={c.slug} className="rounded-xl border p-3 bg-card shadow-xs">
              <div className="flex items-center justify-between gap-2">
                <p className="font-medium">{c.name} <span className="text-xs font-normal text-muted-foreground">({c.kind})</span></p>
                {c.system ? <Badge variant="secondary">built-in</Badge> : (
                  <span className="flex">
                    <Button variant="ghost" size="icon-sm" aria-label={`Rename ${c.name}`} onClick={() => setRenaming({ slug: c.slug, name: c.name })}><Pencil /></Button>
                    <Button variant="ghost" size="icon-sm" aria-label={`Delete ${c.name}`} onClick={() => setRemoving({ slug: c.slug, name: c.name })}><Trash2 /></Button>
                  </span>
                )}
              </div>
              {c.subcategories.length > 0 && (
                <ul className="mt-2 flex flex-wrap gap-1.5">
                  {c.subcategories.map((s) => (
                    <li key={s.slug} className="flex items-center gap-0.5 rounded-full bg-muted px-2.5 py-0.5 text-xs">
                      {s.name}
                      {!s.system && (
                        <>
                          <button type="button" className="ml-1 rounded p-0.5 hover:bg-background" aria-label={`Rename ${s.name}`} onClick={() => setRenaming({ slug: s.slug, name: s.name })}><Pencil className="size-3" /></button>
                          <button type="button" className="rounded p-0.5 hover:bg-background" aria-label={`Delete ${s.name}`} onClick={() => setRemoving({ slug: s.slug, name: s.name })}><Trash2 className="size-3" /></button>
                        </>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </li>
          ))}
        </ul>
      </SectionCard>

      <SectionCard title="Learned rules" description="When you correct a category, the assistant remembers it. Remove a rule to stop applying it to future transactions.">
        {rules.error && <ErrorState error={rules.error} onRetry={rules.reload} />}
        {!rules.data && rules.loading && <LoadingBlock lines={2} label="Loading rules" />}
        {rules.data && rules.data.items.length === 0 && <EmptyState title="No learned rules yet" hint="They appear after you correct an automatic category." />}
        {rules.data && rules.data.items.length > 0 && (
          <ul className="divide-y rounded-xl border bg-card shadow-xs">
            {rules.data.items.map((r) => (
              <li key={r.id} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
                <span>“{r.pattern}” → <strong className="capitalize">{r.category}</strong>{r.subcategory && ` · ${r.subcategory.replace(/_/g, " ")}`} <span className="text-xs text-muted-foreground">used {r.hits}×</span></span>
                <Button variant="ghost" size="icon-sm" aria-label={`Remove rule for ${r.pattern}`} onClick={() => void removeRule(r.id)}><Trash2 /></Button>
              </li>
            ))}
          </ul>
        )}
        <Notes notes={["Existing transactions are never changed by rules: only new ones are categorised with them."]} />
      </SectionCard>

      {creating && <CreateCategory parents={items} onClose={() => setCreating(false)} onSaved={cats.reload} />}
      {renaming && <RenameCategory key={renaming.slug} target={renaming} onClose={() => setRenaming(null)} onSaved={cats.reload} />}
      {removing && <RemoveCategory target={removing} onClose={() => setRemoving(null)} onSaved={cats.reload} />}
    </div>
  );
}

function CreateCategory({ parents, onClose, onSaved }: { parents: CategoryItem[]; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState("");
  const [kind, setKind] = useState<"expense" | "income" | "both">("expense");
  const [parent, setParent] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError("Give it a name.");
    setSaving(true);
    setError(null);
    try {
      await createCategory({ name: name.trim(), kind, parent: parent || undefined });
      toast.success("Category created");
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
          <DialogHeader><DialogTitle>New category</DialogTitle><DialogDescription>Use it when recording transactions, budgets and rules.</DialogDescription></DialogHeader>
          <TextField id="cat-name" label="Name" maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
          <SelectField id="cat-kind" label="Applies to" value={kind} onChange={(e) => setKind(e.target.value as typeof kind)} options={[{ value: "expense", label: "Expenses" }, { value: "income", label: "Income" }, { value: "both", label: "Both" }]} />
          <SelectField id="cat-parent" label="Inside (optional)" value={parent} onChange={(e) => setParent(e.target.value)} options={[{ value: "", label: "Top level" }, ...parents.map((p) => ({ value: p.slug, label: p.name }))]} />
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <DialogFooter><Button type="button" variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" disabled={saving}>{saving && <Loader2 className="animate-spin" />}Create</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function RenameCategory({ target, onClose, onSaved }: { target: { slug: string; name: string }; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(target.name);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError("Give it a name.");
    setSaving(true);
    try {
      await renameCategory(target.slug, name.trim());
      toast.success("Renamed");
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
          <DialogHeader><DialogTitle>Rename category</DialogTitle><DialogDescription>Transactions already using it keep working.</DialogDescription></DialogHeader>
          <TextField id="cat-rename" label="Name" maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <DialogFooter><Button type="button" variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" disabled={saving}>{saving && <Loader2 className="animate-spin" />}Save</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function RemoveCategory({ target, onClose, onSaved }: { target: { slug: string; name: string }; onClose: () => void; onSaved: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await deleteCategory(target.slug);
      toast.success("Category deleted");
      onSaved();
      onClose();
    } catch (err) {
      // e.g. still in use by transactions or budgets: the server explains, we show it as is.
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader><DialogTitle>Delete “{target.name}”?</DialogTitle><DialogDescription>A category that is still used by transactions, budgets or rules can&apos;t be deleted.</DialogDescription></DialogHeader>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        <DialogFooter><Button variant="outline" onClick={onClose}>Keep it</Button><Button variant="destructive" disabled={busy} onClick={() => void confirm()}>Delete</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
