"use client";

import { useState } from "react";
import { Pencil, Plus, Search, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { ToolbarSelect } from "@/components/finance/fields";
import { TransactionDialog } from "@/components/finance/transaction-dialog";
import { EmptyState, ErrorState, LoadingBlock, Notes, errorMessage } from "@/components/finance/ui-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { useAsync } from "@/hooks/use-async";
import { useDebounce } from "@/hooks/use-debounce";
import { dateLabel, formatMoney } from "@/lib/money";
import { deleteTransaction, listCategories, listTransactions } from "@/services/finance";
import type { Transaction, TransactionFilters } from "@/types/finance";

const PAGE = 25;
const MAX_ROWS = 200; // the API's page cap

export function TransactionsTab() {
  const [type, setType] = useState<"all" | "expense" | "income">("all");
  const [status, setStatus] = useState<"" | "posted" | "pending">("");
  const [text, setText] = useState("");
  const [category, setCategory] = useState("");
  const [limit, setLimit] = useState(PAGE);
  const q = useDebounce(text.trim(), 300);
  const cat = useDebounce(category.trim(), 300);
  const filters: TransactionFilters = { type, q: q || undefined, category: cat || undefined, status: status || undefined, limit };
  const list = useAsync((s) => listTransactions(filters, s), [type, status, q, cat, limit]);
  const categories = useAsync((s) => listCategories(s), []);
  const [editing, setEditing] = useState<Transaction | null>(null);
  const [creating, setCreating] = useState(false);
  const [removing, setRemoving] = useState<Transaction | null>(null);
  const [deleting, setDeleting] = useState(false);
  const data = list.data;
  const defaultCurrency = data?.items[0]?.currency ?? "INR";
  const names = categories.data?.items.flatMap((c) => [c.name, ...c.subcategories.map((s) => s.name)]) ?? [];

  async function confirmDelete() {
    if (!removing) return;
    setDeleting(true);
    try {
      await deleteTransaction(removing.id);
      toast.success("Transaction deleted");
      setRemoving(null);
      list.reload();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-48 flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <Input aria-label="Search descriptions and notes" placeholder="Search description or notes" className="h-9 pl-9" value={text} onChange={(e) => { setText(e.target.value); setLimit(PAGE); }} />
        </div>
        <Input aria-label="Filter by category" placeholder="Category" className="h-9 w-36" value={category} onChange={(e) => { setCategory(e.target.value); setLimit(PAGE); }} />
        <ToolbarSelect label="Type" value={type} onChange={(e) => { setType(e.target.value as typeof type); setLimit(PAGE); }}
                       options={[{ value: "all", label: "All types" }, { value: "expense", label: "Expenses" }, { value: "income", label: "Income" }]} />
        <ToolbarSelect label="Status" value={status} onChange={(e) => { setStatus(e.target.value as typeof status); setLimit(PAGE); }}
                       options={[{ value: "", label: "Any status" }, { value: "posted", label: "Posted" }, { value: "pending", label: "Pending" }]} />
        <Button onClick={() => setCreating(true)}><Plus />Add</Button>
      </div>

      {list.error && <ErrorState error={list.error} onRetry={list.reload} />}
      {!data && list.loading && <LoadingBlock lines={5} label="Loading transactions" />}

      {data && data.items.length === 0 && !list.error && (
        <EmptyState title={q || cat || status || type !== "all" ? "No transactions match these filters" : "No transactions yet"}
                    hint={q || cat || status || type !== "all" ? "Try clearing a filter." : "Add one, upload a statement, or tell the assistant to record it."}
                    action={<Button onClick={() => setCreating(true)}><Plus />Add a transaction</Button>} />
      )}

      {data && data.items.length > 0 && (
        <>
          <div className="overflow-x-auto rounded-xl border bg-card">
            <table className="w-full text-sm">
              <caption className="sr-only">Transactions</caption>
              <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
                <tr><th scope="col" className="px-3 py-2">Date</th><th scope="col" className="px-3 py-2">Description</th><th scope="col" className="px-3 py-2">Category</th>
                  <th scope="col" className="px-3 py-2 text-right">Amount</th><th scope="col" className="px-3 py-2"><span className="sr-only">Actions</span></th></tr>
              </thead>
              <tbody className="divide-y">
                {data.items.map((t) => (
                  <tr key={t.id}>
                    <td className="whitespace-nowrap px-3 py-2 tabular-nums">{dateLabel(t.date)}</td>
                    <td className="max-w-64 px-3 py-2">
                      <span className="block truncate">{t.description ?? <span className="text-muted-foreground">No description</span>}</span>
                      {t.notes && <span className="block truncate text-xs text-muted-foreground">{t.notes}</span>}
                      {t.status === "pending" && <Badge variant="outline" className="mt-1">Pending</Badge>}
                    </td>
                    <td className="px-3 py-2">
                      <span className="capitalize">{t.category}</span>{t.subcategory && <span className="text-muted-foreground"> · {t.subcategory.replace(/_/g, " ")}</span>}
                      {["rule", "learned", "llm"].includes(t.category_source) && <Badge variant="secondary" className="ml-2" title={`Chosen automatically (${t.category_source}, ${Math.round(t.category_confidence * 100)}% sure). Edit it if it is wrong.`}>auto</Badge>}
                      {!t.category_recognized && <Badge variant="outline" className="ml-2" title="This is your own wording, not a built-in category">custom</Badge>}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 text-right font-medium tabular-nums">{t.type === "income" ? "+" : "−"}{formatMoney(t.amount, t.currency)}</td>
                    <td className="whitespace-nowrap px-3 py-2 text-right">
                      <Button variant="ghost" size="icon-sm" aria-label={`Edit ${t.description ?? t.category}`} onClick={() => setEditing(t)}><Pencil /></Button>
                      <Button variant="ghost" size="icon-sm" aria-label={`Delete ${t.description ?? t.category}`} onClick={() => setRemoving(t)}><Trash2 /></Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-muted-foreground">
              Showing {data.items.length} of {data.total}.{" "}
              {data.totals.map((t) => `${t.currency}: income ${formatMoney(t.income, t.currency)}, expenses ${formatMoney(t.expense, t.currency)}`).join(" · ")}
            </p>
            {data.items.length < data.total && limit < MAX_ROWS && <Button variant="outline" size="sm" disabled={list.loading} onClick={() => setLimit(Math.min(MAX_ROWS, limit + PAGE))}>Show more</Button>}
            {data.items.length < data.total && limit >= MAX_ROWS && <span className="text-xs text-muted-foreground">Showing the first {MAX_ROWS}. Narrow the filters to see others.</span>}
          </div>
          {data.truncated && <Notes notes={["There are more matching transactions than could be read, so these totals are incomplete."]} />}
          <Notes notes={["Totals count posted transactions only; pending ones are listed but never added up."]} />
        </>
      )}

      {creating && <TransactionDialog open onOpenChange={(o) => !o && setCreating(false)} defaultCurrency={defaultCurrency} categories={names} onSaved={list.reload} />}
      {editing && <TransactionDialog key={editing.id} open onOpenChange={(o) => !o && setEditing(null)} transaction={editing} defaultCurrency={defaultCurrency} categories={names} onSaved={list.reload} />}

      <Dialog open={Boolean(removing)} onOpenChange={(o) => !o && setRemoving(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete this transaction?</DialogTitle>
            <DialogDescription>
              {removing && `${removing.description ?? removing.category}: ${formatMoney(removing.amount, removing.currency)} on ${dateLabel(removing.date)}. It disappears from your totals and budgets; its history is kept.`}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setRemoving(null)}>Keep it</Button>
            <Button variant="destructive" disabled={deleting} onClick={() => void confirmDelete()}>Delete</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
