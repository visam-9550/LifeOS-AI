"use client";

import { useState } from "react";
import { Search, SlidersHorizontal, X } from "lucide-react";
import { TextField, ToolbarSelect } from "@/components/finance/fields";
import { Button } from "@/components/ui/button";
import { activeFilterCount, EMPTY_FILTERS } from "@/lib/email-query";
import type { Account, Folder, SearchFilters } from "@/types/email";

const FOLDERS: { value: Folder; label: string }[] = [
  { value: "inbox", label: "Inbox" }, { value: "sent", label: "Sent" }, { value: "drafts", label: "Drafts" }, { value: "anywhere", label: "All mail" },
];

/** Gmail's search bar: a rounded search box with an options button that opens the advanced fields (from, to, subject, dates, flags). */
export function MailFilters({ accounts, applied, onApply, disabled }: { accounts: Account[]; applied: SearchFilters; onApply: (f: SearchFilters) => void; disabled?: boolean }) {
  const [draft, setDraft] = useState<SearchFilters>(applied);
  const [open, setOpen] = useState(false);
  const [seen, setSeen] = useState(applied);
  if (seen !== applied) { // the folder list on the left changes what is applied: keep the box in step
    setSeen(applied);
    setDraft(applied);
  }
  const set = <K extends keyof SearchFilters>(key: K, value: SearchFilters[K]) => setDraft((d) => ({ ...d, [key]: value }));
  const count = activeFilterCount(draft) - (draft.q.trim() ? 1 : 0) - (draft.folder !== "inbox" ? 1 : 0);
  const badRange = !!draft.after && !!draft.before && draft.after > draft.before;

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (badRange) return;
    onApply(draft);
  }
  function clear() {
    const next = { ...EMPTY_FILTERS, account_id: draft.account_id };
    setDraft(next);
    onApply(next);
  }

  return (
    <form onSubmit={submit} role="search" aria-label="Search mail" className="space-y-3">
      <div className="flex items-center gap-2 rounded-full border bg-muted/50 pl-4 pr-1.5 focus-within:bg-card focus-within:shadow-sm focus-within:ring-2 focus-within:ring-ring/40">
        <Search className="size-4 shrink-0 text-muted-foreground" aria-hidden />
        <label htmlFor="mail-q" className="sr-only">Search words</label>
        <input id="mail-q" type="search" value={draft.q} onChange={(e) => set("q", e.target.value)} placeholder="Search mail"
               className="h-11 min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground" />
        <Button type="button" variant="ghost" size="icon" aria-label={`Search options${count > 0 ? ` (${count} set)` : ""}`} aria-expanded={open} aria-controls="mail-more-filters" onClick={() => setOpen((o) => !o)}
                className="relative rounded-full">
          <SlidersHorizontal />{count > 0 && <span aria-hidden className="absolute right-1 top-1 size-2 rounded-full bg-primary" />}
        </Button>
        <Button type="submit" size="sm" disabled={disabled || badRange} className="rounded-full px-4">Search</Button>
      </div>
      {open && (
        <div id="mail-more-filters" className="space-y-3 rounded-2xl border bg-card p-4 shadow-sm">
          <div className="grid gap-3 sm:grid-cols-3">
            <TextField id="mail-sender" label="From" value={draft.sender} onChange={(e) => set("sender", e.target.value)} />
            <TextField id="mail-recipient" label="To" value={draft.recipient} onChange={(e) => set("recipient", e.target.value)} />
            <TextField id="mail-subject" label="Subject" value={draft.subject} onChange={(e) => set("subject", e.target.value)} />
            <TextField id="mail-after" label="Date after" type="date" value={draft.after} onChange={(e) => set("after", e.target.value)} />
            <TextField id="mail-before" label="Date before" type="date" value={draft.before} onChange={(e) => set("before", e.target.value)}
                       error={badRange ? "The end date is before the start date." : undefined} />
            <div className="flex flex-wrap items-end gap-2">
              <ToolbarSelect label="Search in" value={draft.folder} onChange={(e) => set("folder", e.target.value as Folder)} options={FOLDERS} className="h-10" />
              {accounts.length > 1 && (
                <ToolbarSelect label="Account" value={draft.account_id} onChange={(e) => set("account_id", e.target.value)} className="h-10"
                               options={[{ value: "", label: "Default account" }, ...accounts.map((a) => ({ value: a.id, label: a.email }))]} />
              )}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-4 text-sm">
            {([["unread", "Unread"], ["starred", "Starred"], ["has_attachment", "Has attachment"]] as const).map(([key, label]) => (
              <label key={key} className="flex items-center gap-2">
                <input type="checkbox" checked={draft[key]} onChange={(e) => set(key, e.target.checked)} />{label}
              </label>
            ))}
            <Button type="button" variant="ghost" size="sm" onClick={clear}><X />Clear all</Button>
          </div>
        </div>
      )}
    </form>
  );
}
