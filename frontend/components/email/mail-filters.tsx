"use client";

import { useState } from "react";
import { Search, SlidersHorizontal, X } from "lucide-react";
import { TextField, ToolbarSelect } from "@/components/finance/fields";
import { Button } from "@/components/ui/button";
import { activeFilterCount, EMPTY_FILTERS } from "@/lib/email-query";
import type { Account, Folder, SearchFilters } from "@/types/email";

const FOLDERS: { value: Folder; label: string }[] = [
  { value: "inbox", label: "Inbox" }, { value: "sent", label: "Sent" }, { value: "drafts", label: "Drafts" }, { value: "anywhere", label: "Anywhere" },
];

export function MailFilters({ accounts, applied, onApply, disabled }: { accounts: Account[]; applied: SearchFilters; onApply: (f: SearchFilters) => void; disabled?: boolean }) {
  const [draft, setDraft] = useState<SearchFilters>(applied);
  const [open, setOpen] = useState(false);
  const set = <K extends keyof SearchFilters>(key: K, value: SearchFilters[K]) => setDraft((d) => ({ ...d, [key]: value }));
  const count = activeFilterCount(draft) - (draft.q.trim() ? 1 : 0);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (draft.after && draft.before && draft.after > draft.before) return;
    onApply(draft);
  }
  function clear() {
    const next = { ...EMPTY_FILTERS, account_id: draft.account_id };
    setDraft(next);
    onApply(next);
  }
  const badRange = !!draft.after && !!draft.before && draft.after > draft.before;

  return (
    <form onSubmit={submit} role="search" aria-label="Search mail" className="space-y-3 rounded-2xl border bg-card p-4">
      <div className="flex flex-wrap items-center gap-2">
        <div className="min-w-48 flex-1">
          <label htmlFor="mail-q" className="sr-only">Search words</label>
          <input id="mail-q" type="search" value={draft.q} onChange={(e) => set("q", e.target.value)} placeholder="Search words in your mail"
                 className="flex h-10 w-full rounded-lg border border-input bg-transparent px-3 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50" />
        </div>
        <ToolbarSelect label="Folder" value={draft.folder} onChange={(e) => set("folder", e.target.value as Folder)} options={FOLDERS} className="h-10" />
        {accounts.length > 1 && (
          <ToolbarSelect label="Account" value={draft.account_id} onChange={(e) => set("account_id", e.target.value)} className="h-10"
                         options={[{ value: "", label: "Default account" }, ...accounts.map((a) => ({ value: a.id, label: a.email }))]} />
        )}
        <Button type="submit" disabled={disabled || badRange}><Search />Search</Button>
        <Button type="button" variant="outline" aria-expanded={open} aria-controls="mail-more-filters" onClick={() => setOpen((o) => !o)}>
          <SlidersHorizontal />Filters{count > 0 ? ` (${count})` : ""}
        </Button>
      </div>
      {open && (
        <div id="mail-more-filters" className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-3">
            <TextField id="mail-sender" label="From (sender)" value={draft.sender} onChange={(e) => set("sender", e.target.value)} />
            <TextField id="mail-recipient" label="To (recipient)" value={draft.recipient} onChange={(e) => set("recipient", e.target.value)} />
            <TextField id="mail-subject" label="Subject contains" value={draft.subject} onChange={(e) => set("subject", e.target.value)} />
            <TextField id="mail-after" label="Received after" type="date" value={draft.after} onChange={(e) => set("after", e.target.value)} />
            <TextField id="mail-before" label="Received before" type="date" value={draft.before} onChange={(e) => set("before", e.target.value)}
                       error={badRange ? "The end date is before the start date." : undefined} />
          </div>
          <div className="flex flex-wrap gap-4 text-sm">
            {([["unread", "Unread only"], ["starred", "Starred only"], ["has_attachment", "Has attachment"]] as const).map(([key, label]) => (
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
