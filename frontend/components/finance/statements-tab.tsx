"use client";

import { useRef, useState } from "react";
import { Check, FileUp, Loader2, RotateCcw, Trash2, Undo2, Upload, X } from "lucide-react";
import { toast } from "sonner";
import { ToolbarSelect } from "@/components/finance/fields";
import { EmptyState, ErrorState, LoadingBlock, Notes, SectionCard, errorMessage } from "@/components/finance/ui-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { useAsync } from "@/hooks/use-async";
import { isCurrencyCode, isValidAmount } from "@/lib/finance-input";
import { dateLabel, formatMoney } from "@/lib/money";
import {
  deleteStatement, extractStatement, getStatement, importStatement, listStatements, reviewStatement, rollbackStatement,
  statementRows, uploadStatement,
} from "@/services/finance";
import type { RowStatus, RowUpdate, Statement, StatementRow, StatementStatus } from "@/types/finance";

export const MAX_UPLOAD_BYTES = 5 * 1024 * 1024;

/** Client-side pre-check so an obviously wrong file never travels; the server re-validates the content itself. */
export function checkUpload(file: { name: string; size: number }): string | null {
  if (!file.name.toLowerCase().endsWith(".csv")) return "Only CSV statements are supported right now.";
  if (file.size === 0) return "That file is empty.";
  if (file.size > MAX_UPLOAD_BYTES) return "That file is over 5 MB. Export a shorter date range and try again.";
  return null;
}

const STATUS_LABEL: Record<StatementStatus, string> = {
  uploaded: "Uploaded", extracted: "Ready to review", in_review: "In review", importing: "Importing…",
  imported: "Imported", import_failed: "Import failed", rolled_back: "Rolled back", failed: "Could not read",
};
const ROW_LABEL: Record<RowStatus, string> = {
  pending: "Needs review", invalid: "Invalid", duplicate: "Possible duplicate", approved: "Approved",
  rejected: "Rejected", imported: "Imported", rolled_back: "Rolled back",
};

export function StatementsTab() {
  const list = useAsync((s) => listStatements(s), []);
  const [selected, setSelected] = useState<string | null>(null);
  const [currency, setCurrency] = useState("INR");
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  async function onFile(file: File | undefined) {
    if (!file) return;
    const problem = checkUpload(file) ?? (isCurrencyCode(currency) ? null : "Use a 3-letter currency code such as INR.");
    if (problem) return setUploadError(problem);
    setUploadError(null);
    setUploading(true);
    try {
      const st = await uploadStatement(file, currency.toUpperCase());
      toast.success("Uploaded. Next: read the rows.");
      list.reload();
      setSelected(st.id);
    } catch (e) {
      setUploadError(errorMessage(e));
    } finally {
      setUploading(false);
      if (input.current) input.current.value = "";
    }
  }

  return (
    <div className="space-y-6">
      <SectionCard title="Upload a statement" description="CSV only, up to 5 MB. Nothing is recorded until you review the rows and import.">
        <div className="flex flex-wrap items-end gap-3">
          <div className="grid gap-1.5">
            <label htmlFor="st-currency" className="text-sm font-medium">Currency of this statement</label>
            <Input id="st-currency" className="w-28" maxLength={3} value={currency} onChange={(e) => setCurrency(e.target.value)} />
          </div>
          <input ref={input} type="file" accept=".csv,text/csv" className="sr-only" aria-label="Choose a CSV statement" onChange={(e) => void onFile(e.target.files?.[0])} />
          <Button disabled={uploading} onClick={() => input.current?.click()}>{uploading ? <Loader2 className="animate-spin" /> : <Upload />}Choose CSV file</Button>
        </div>
        {uploadError && <p role="alert" className="text-sm text-destructive">{uploadError}</p>}
      </SectionCard>

      <SectionCard title="Your statements">
        {list.error && <ErrorState error={list.error} onRetry={list.reload} />}
        {!list.data && list.loading && <LoadingBlock lines={2} label="Loading statements" />}
        {list.data && list.data.items.length === 0 && <EmptyState title="No statements yet" hint="Export a CSV from your bank and upload it above." />}
        {list.data && list.data.items.length > 0 && (
          <ul className="divide-y rounded-xl border bg-card shadow-xs">
            {list.data.items.map((s) => (
              <li key={s.id}>
                <button type="button" aria-pressed={selected === s.id} onClick={() => setSelected(selected === s.id ? null : s.id)}
                        className="flex w-full flex-wrap items-center justify-between gap-2 px-3 py-3 text-left text-sm hover:bg-muted/50 aria-pressed:bg-muted/60">
                  <span className="flex items-center gap-2"><FileUp className="size-4 text-muted-foreground" aria-hidden />{s.filename}</span>
                  <span className="flex items-center gap-2 text-xs text-muted-foreground">{s.row_counts.total} rows · {dateLabel(s.created_at.slice(0, 10))}<Badge variant="outline">{STATUS_LABEL[s.status]}</Badge></span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </SectionCard>

      {selected && <StatementDetail key={selected} id={selected} onChanged={list.reload} onDeleted={() => { setSelected(null); list.reload(); }} />}
    </div>
  );
}

function StatementDetail({ id, onChanged, onDeleted }: { id: string; onChanged: () => void; onDeleted: () => void }) {
  const st = useAsync((s) => getStatement(id, s), [id]);
  const [filter, setFilter] = useState<RowStatus | "">("");
  const [page, setPage] = useState(1);
  const hasRows = Boolean(st.data && st.data.status !== "uploaded" && st.data.status !== "failed");
  const rows = useAsync(async (s) => (hasRows ? statementRows(id, { status: filter || undefined, page }, s) : null), [id, filter, page, hasRows, st.data?.updated_at]);
  const [busy, setBusy] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<"import" | "rollback" | "delete" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const s: Statement | undefined = st.data ?? undefined;

  async function run<T>(name: string, fn: () => Promise<T>, done: (r: T) => string) {
    setBusy(name);
    setError(null);
    try {
      const r = await fn();
      toast.success(done(r));
      st.reload();
      onChanged();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(null);
      setConfirm(null);
    }
  }

  if (st.error) return <ErrorState error={st.error} onRetry={st.reload} />;
  if (!s) return <LoadingBlock lines={3} label="Loading statement" />;

  const c = s.row_counts;
  const reviewable = s.status === "extracted" || s.status === "in_review";
  const approvable = c.pending + c.duplicate > 0 || c.approved > 0;

  return (
    <SectionCard title={s.filename} description={`${STATUS_LABEL[s.status]} · ${s.currency} · ${(s.size_bytes / 1024).toFixed(0)} KB`}
                 actions={<Button variant="ghost" size="sm" onClick={() => setConfirm("delete")}><Trash2 />Delete</Button>}>
      {s.error && <p role="alert" className="text-sm text-destructive">{s.error}</p>}
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}

      {(s.status === "uploaded") && <Button disabled={busy !== null} onClick={() => void run("extract", () => extractStatement(id), () => "Rows read. Please review them.")}>{busy === "extract" && <Loader2 className="animate-spin" />}Read the rows</Button>}

      {hasRows && (
        <>
          <dl className="flex flex-wrap gap-x-5 gap-y-1 text-sm" aria-label="Row counts">
            {(["pending", "approved", "duplicate", "invalid", "rejected", "imported"] as const).map((k) => c[k] > 0 && <div key={k} className="flex gap-1.5"><dt className="text-muted-foreground">{ROW_LABEL[k]}</dt><dd className="font-medium tabular-nums">{c[k]}</dd></div>)}
          </dl>
          {c.needs_category > 0 && <p className="text-sm">{c.needs_category} row{c.needs_category === 1 ? "" : "s"} still need a category before they can be approved.</p>}

          <div className="flex flex-wrap items-center gap-2">
            <ToolbarSelect label="Show rows" value={filter} onChange={(e) => { setFilter(e.target.value as RowStatus | ""); setPage(1); }}
                           options={[{ value: "", label: "All rows" }, ...(Object.keys(ROW_LABEL) as RowStatus[]).map((k) => ({ value: k, label: ROW_LABEL[k] }))]} />
            {reviewable && <Button variant="outline" size="sm" disabled={busy !== null} onClick={() => void run("approve", () => reviewStatement(id, { approve_all_valid: true }), (r) => `${r.applied} row${r.applied === 1 ? "" : "s"} approved`)}><Check />Approve all valid rows</Button>}
            {reviewable && <Button size="sm" disabled={busy !== null || c.approved === 0} onClick={() => setConfirm("import")}>Import {c.approved} approved</Button>}
            {s.status === "imported" && <Button variant="outline" size="sm" disabled={busy !== null} onClick={() => setConfirm("rollback")}><Undo2 />Roll back import</Button>}
          </div>

          {rows.error && <ErrorState error={rows.error} onRetry={rows.reload} />}
          {rows.data === undefined || rows.data === null ? (rows.loading && <LoadingBlock lines={3} label="Loading rows" />) : rows.data.items.length === 0 ? (
            <EmptyState title="No rows in this view" />
          ) : (
            <>
              <div className="overflow-x-auto rounded-xl border bg-card shadow-xs">
                <table className="w-full text-sm">
                  <caption className="sr-only">Statement rows</caption>
                  <thead className="bg-muted/50 text-left text-xs text-muted-foreground"><tr>
                    <th scope="col" className="px-3 py-2">Date</th><th scope="col" className="px-3 py-2">Description</th><th scope="col" className="px-3 py-2">Category</th>
                    <th scope="col" className="px-3 py-2 text-right">Amount</th><th scope="col" className="px-3 py-2">Status</th><th scope="col" className="px-3 py-2"><span className="sr-only">Actions</span></th></tr></thead>
                  <tbody className="divide-y">
                    {rows.data.items.map((r) => <RowLine key={r.index} row={r} editable={reviewable} busy={busy !== null} currency={s.currency}
                                                         onUpdate={(u) => run("row", () => reviewStatement(id, { updates: [u] }).then((res) => { if (res.errors.length) throw new Error(res.errors[0].message); return res; }), () => "Row updated")} />)}
                  </tbody>
                </table>
              </div>
              <div className="flex items-center justify-between text-sm text-muted-foreground">
                <span>Page {rows.data.page} · {rows.data.total} rows</span>
                <span className="flex gap-2"><Button variant="outline" size="sm" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button><Button variant="outline" size="sm" disabled={!rows.data.has_more} onClick={() => setPage(page + 1)}>Next</Button></span>
              </div>
            </>
          )}
        </>
      )}

      {s.warnings.length > 0 && <Notes notes={s.warnings} />}
      {!approvable && reviewable && <Notes notes={["No row is approved yet. Nothing will be imported until you approve some."]} />}

      <Dialog open={confirm !== null} onOpenChange={(o) => !o && setConfirm(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{confirm === "import" ? `Import ${c.approved} transactions?` : confirm === "rollback" ? "Roll back this import?" : "Delete this statement?"}</DialogTitle>
            <DialogDescription>
              {confirm === "import" && "Approved rows become transactions and count toward totals and budgets. Importing the same file twice is safe: duplicates are skipped."}
              {confirm === "rollback" && "The transactions created by this import are removed. The statement stays so you can review again."}
              {confirm === "delete" && "The uploaded file and its review rows are removed. Transactions already imported are kept: roll back first to remove them."}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirm(null)}>Cancel</Button>
            <Button variant={confirm === "import" ? "default" : "destructive"} disabled={busy !== null}
                    onClick={() => void (confirm === "import" ? run("import", () => importStatement(id), (r) => `${r.imported} imported${r.already_imported ? `, ${r.already_imported} already there` : ""}${r.failed ? `, ${r.failed} failed` : ""}`)
                      : confirm === "rollback" ? run("rollback", () => rollbackStatement(id), (r) => `${r.rolled_back} removed`)
                      : deleteStatement(id).then(onDeleted).catch((e) => { setError(errorMessage(e)); setConfirm(null); }))}>
              {busy && <Loader2 className="animate-spin" />}{confirm === "import" ? "Import" : confirm === "rollback" ? "Roll back" : "Delete"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </SectionCard>
  );
}

function RowLine({ row: r, editable, busy, currency, onUpdate }: { row: StatementRow; editable: boolean; busy: boolean; currency: string; onUpdate: (u: RowUpdate) => void }) {
  const [editing, setEditing] = useState(false);
  const [category, setCategory] = useState(r.category ?? "");
  const [amount, setAmount] = useState(r.amount ?? "");
  const [localError, setLocalError] = useState<string | null>(null);
  const locked = !editable || r.status === "imported" || r.status === "rolled_back";

  function save() {
    if (amount && !isValidAmount(amount)) return setLocalError("Amount like 450.50");
    const u: RowUpdate = { index: r.index };
    if (category.trim() && category.trim() !== (r.category ?? "")) u.category = category.trim();
    if (amount && amount !== r.amount) u.amount = amount;
    setLocalError(null);
    setEditing(false);
    if (Object.keys(u).length > 1) onUpdate(u);
  }

  return (
    <tr>
      <td className="whitespace-nowrap px-3 py-2 tabular-nums">{r.date ? dateLabel(r.date) : <span className="text-muted-foreground">Missing</span>}</td>
      <td className="max-w-64 px-3 py-2"><span className="block truncate">{r.description}</span>{r.issues.map((i) => <span key={i} className="block text-xs text-muted-foreground">{i}</span>)}</td>
      <td className="px-3 py-2">
        {editing ? <Input aria-label={`Category for row ${r.index + 1}`} className="h-8 w-32" value={category} onChange={(e) => setCategory(e.target.value)} />
          : r.category ? <span className="capitalize">{r.category}</span> : <span className="text-muted-foreground">Needs one</span>}
      </td>
      <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">
        {editing ? <Input aria-label={`Amount for row ${r.index + 1}`} inputMode="decimal" className="h-8 w-24 text-right" value={amount} onChange={(e) => setAmount(e.target.value)} />
          : r.amount ? `${r.type === "income" ? "+" : "−"}${formatMoney(r.amount, r.currency || currency)}` : <span className="text-muted-foreground">Missing</span>}
        {localError && <span role="alert" className="block text-xs text-destructive">{localError}</span>}
      </td>
      <td className="px-3 py-2"><Badge variant="outline">{ROW_LABEL[r.status]}</Badge>{r.edited && <span className="ml-1 text-xs text-muted-foreground">edited</span>}</td>
      <td className="whitespace-nowrap px-3 py-2 text-right">
        {!locked && (editing ? (
          <><Button variant="ghost" size="sm" onClick={save}>Save</Button><Button variant="ghost" size="sm" onClick={() => setEditing(false)}>Cancel</Button></>
        ) : (
          <>
            <Button variant="ghost" size="sm" disabled={busy} onClick={() => setEditing(true)}>Edit</Button>
            {r.status !== "approved" && r.status !== "invalid" && <Button variant="ghost" size="icon-sm" aria-label={`Approve row ${r.index + 1}`} disabled={busy} onClick={() => onUpdate({ index: r.index, action: "approve" })}><Check /></Button>}
            {r.status !== "rejected" && <Button variant="ghost" size="icon-sm" aria-label={`Reject row ${r.index + 1}`} disabled={busy} onClick={() => onUpdate({ index: r.index, action: "reject" })}><X /></Button>}
            {(r.status === "approved" || r.status === "rejected") && <Button variant="ghost" size="icon-sm" aria-label={`Reset row ${r.index + 1}`} disabled={busy} onClick={() => onUpdate({ index: r.index, action: "reset" })}><RotateCcw /></Button>}
          </>
        ))}
      </td>
    </tr>
  );
}
