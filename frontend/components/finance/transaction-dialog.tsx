"use client";

import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2, TriangleAlert } from "lucide-react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";
import { Field, SelectField, TextField } from "@/components/finance/fields";
import { errorMessage } from "@/components/finance/ui-states";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { ApiError } from "@/services/api-client";
import { createTransaction, updateTransaction } from "@/services/finance";
import type { Transaction, TransactionInput, TransactionPatch } from "@/types/finance";

export const transactionSchema = z.object({
  kind: z.enum(["expense", "income"]),
  amount: z.string().trim().regex(/^\d{1,12}(\.\d{1,2})?$/, "Enter an amount such as 450 or 450.50").refine((v) => Number(v) > 0, "The amount must be more than zero"),
  currency: z.string().trim().regex(/^[A-Za-z]{3}$/, "Use a 3-letter currency code such as INR"),
  date: z.string().optional(),
  category: z.string().trim().max(60, "Keep the category under 60 characters").optional(),
  description: z.string().trim().max(300, "Keep the description under 300 characters").optional(),
  notes: z.string().trim().max(1000, "Keep notes under 1000 characters").optional(),
  pending: z.boolean(),
}).refine((v) => Boolean(v.category) || Boolean(v.description), { path: ["category"], message: "Give a category, or a description so one can be suggested" });
export type TransactionFormValues = z.infer<typeof transactionSchema>;

interface DuplicateInfo { id: string; date: string; amount: string; description: string }
interface Option { slug: string; name: string }

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  transaction?: Transaction;
  defaultCurrency: string;
  categories: string[];
  onSaved: () => void;
}

export function TransactionDialog({ open, onOpenChange, ...rest }: Props) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90dvh] max-w-lg overflow-y-auto">
        <TransactionForm onDone={() => onOpenChange(false)} {...rest} />
      </DialogContent>
    </Dialog>
  );
}

function TransactionForm({ transaction, defaultCurrency, categories, onSaved, onDone }: Omit<Props, "open" | "onOpenChange"> & { onDone: () => void }) {
  const editing = Boolean(transaction);
  const { register, handleSubmit, setValue, formState: { errors } } = useForm<TransactionFormValues>({
    resolver: zodResolver(transactionSchema),
    defaultValues: {
      kind: transaction?.type ?? "expense", amount: transaction?.amount ?? "", currency: transaction?.currency ?? defaultCurrency,
      date: transaction?.date ?? "", category: transaction?.category ?? "", description: transaction?.description ?? "",
      notes: transaction?.notes ?? "", pending: transaction?.status === "pending",
    },
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [duplicates, setDuplicates] = useState<DuplicateInfo[] | null>(null);
  const [options, setOptions] = useState<Option[] | null>(null);

  async function save(values: TransactionFormValues, allowDuplicate = false) {
    setSaving(true);
    setError(null);
    try {
      if (transaction) {
        const patch = changedFields(transaction, values);
        if (Object.keys(patch).length === 0) { onDone(); return; }
        await updateTransaction(transaction.id, patch);
        toast.success("Transaction updated");
      } else {
        const body: TransactionInput = {
          amount: values.amount, currency: values.currency.toUpperCase(), category: values.category || undefined,
          description: values.description || undefined, notes: values.notes || undefined, date: values.date || undefined,
          status: values.pending ? "pending" : "posted", allow_duplicate: allowDuplicate || undefined,
        };
        await createTransaction(values.kind, body);
        toast.success(values.kind === "income" ? "Income recorded" : "Expense recorded");
      }
      onSaved();
      onDone();
    } catch (e) {
      if (e instanceof ApiError && e.code === "possible_duplicate") setDuplicates((e.details as unknown as DuplicateInfo[]) ?? []);
      else if (e instanceof ApiError && e.code === "ambiguous_category") setOptions((e.details as unknown as Option[]) ?? []);
      else setError(errorMessage(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={handleSubmit((v) => save(v))} noValidate className="grid gap-4">
      <DialogHeader>
        <DialogTitle>{editing ? "Edit transaction" : "Add a transaction"}</DialogTitle>
        <DialogDescription>{editing ? "Only the fields you change are saved." : "Recorded exactly as you enter it. Nothing is converted or estimated."}</DialogDescription>
      </DialogHeader>

      {!editing && <SelectField id="tx-kind" label="Type" {...register("kind")} options={[{ value: "expense", label: "Expense" }, { value: "income", label: "Income" }]} />}
      <div className="grid grid-cols-2 gap-3">
        <TextField id="tx-amount" label="Amount" inputMode="decimal" placeholder="450.00" error={errors.amount?.message} {...register("amount")} />
        <TextField id="tx-currency" label="Currency" maxLength={3} placeholder="INR" error={errors.currency?.message} {...register("currency")} />
      </div>
      <TextField id="tx-date" label="Date" type="date" hint="Leave empty for today." {...register("date")} />
      <TextField id="tx-category" label="Category" list="tx-category-options" placeholder="e.g. groceries" error={errors.category?.message} {...register("category")} />
      <datalist id="tx-category-options">{categories.map((c) => <option key={c} value={c} />)}</datalist>
      <TextField id="tx-description" label="Description" placeholder="e.g. Big Bazaar" error={errors.description?.message} {...register("description")} />
      <Field id="tx-notes" label="Notes" error={errors.notes?.message}><Textarea id="tx-notes" rows={2} {...register("notes")} /></Field>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4" {...register("pending")} />Not posted yet (pending: left out of totals and budgets)</label>

      {options && (
        <div role="alert" className="grid gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-sm">
          <p className="flex items-center gap-2 font-medium"><TriangleAlert className="size-4" aria-hidden />I couldn’t tell which category fits. Pick one:</p>
          <div className="flex flex-wrap gap-1.5">
            {options.slice(0, 16).map((o) => (
              <Button key={o.slug} type="button" size="sm" variant="outline" onClick={() => { setValue("category", o.slug); setOptions(null); }}>{o.name}</Button>
            ))}
          </div>
        </div>
      )}
      {duplicates && (
        <div role="alert" className="grid gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-sm">
          <p className="flex items-center gap-2 font-medium"><TriangleAlert className="size-4" aria-hidden />This looks like a transaction you already recorded.</p>
          <ul className="list-inside list-disc text-xs text-muted-foreground">
            {duplicates.slice(0, 3).map((d) => <li key={d.id}>{d.date}: {d.amount}{d.description ? ` (${d.description})` : ""}</li>)}
          </ul>
          <Button type="button" size="sm" variant="outline" className="w-fit" disabled={saving} onClick={handleSubmit((v) => save(v, true))}>It’s a separate one: record anyway</Button>
        </div>
      )}
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}

      <DialogFooter>
        <Button type="button" variant="outline" onClick={onDone}>Cancel</Button>
        <Button type="submit" disabled={saving}>{saving && <Loader2 className="animate-spin" />}{editing ? "Save changes" : "Add"}</Button>
      </DialogFooter>
    </form>
  );
}

/** Only what the user changed: resending an unchanged category would overwrite how it was categorised. */
export function changedFields(original: Transaction, v: TransactionFormValues): TransactionPatch {
  const patch: TransactionPatch = {};
  if (v.amount !== original.amount) patch.amount = v.amount;
  if (v.currency.toUpperCase() !== original.currency) { patch.currency = v.currency.toUpperCase(); patch.amount = patch.amount ?? v.amount; }
  if ((v.category ?? "") !== original.category && v.category) patch.category = v.category;
  // an emptied field is sent as "" so the server clears it (leaving it out would keep the old text)
  if ((v.description ?? "") !== (original.description ?? "")) patch.description = v.description ?? "";
  if ((v.notes ?? "") !== (original.notes ?? "")) patch.notes = v.notes ?? "";
  if (v.date && v.date !== original.date) patch.date = v.date;
  const status = v.pending ? "pending" : "posted";
  if (status !== original.status) patch.status = status;
  return patch;
}
