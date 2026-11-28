"use client";

import { useState } from "react";
import { Plus, Star, X } from "lucide-react";
import { ToolbarSelect } from "@/components/finance/fields";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { detectSenderKind } from "@/lib/email-priority";
import { cn } from "@/lib/utils";
import type { SenderPref, SenderRole } from "@/types/email-priority";

const ROLES: { value: SenderRole; label: string }[] = [
  { value: "other", label: "Contact" }, { value: "manager", label: "Manager / lead" }, { value: "colleague", label: "Colleague" },
  { value: "client", label: "Client" }, { value: "customer", label: "Customer" }, { value: "family", label: "Family" },
];
const KIND_LABEL = { email: "Address", domain: "Domain", name: "Name" } as const;

/** People, addresses and whole domains whose mail deserves attention. A VIP sender is never ranked below "high". */
export function SenderEditor({ senders, onChange }: { senders: SenderPref[]; onChange: (next: SenderPref[]) => void }) {
  const [value, setValue] = useState("");
  const [role, setRole] = useState<SenderRole>("other");
  const [vip, setVip] = useState(false);
  const kind = detectSenderKind(value);

  function add() {
    const v = value.trim().toLowerCase().replace(/^@/, "");
    if (!v || senders.some((s) => s.value === v && s.kind === kind) || senders.length >= 100) return;
    onChange([...senders, { kind, value: v, role, vip }]);
    setValue("");
    setVip(false);
  }
  const patch = (i: number, change: Partial<SenderPref>) => onChange(senders.map((s, j) => (j === i ? { ...s, ...change } : s)));

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <label htmlFor="pref-sender" className="sr-only">Email address, domain or name</label>
        <Input id="pref-sender" className="min-w-52 flex-1" value={value} maxLength={120} placeholder="name@company.com, company.com or a person's name"
               onChange={(e) => setValue(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} />
        <ToolbarSelect label="Role of the new sender" value={role} onChange={(e) => setRole(e.target.value as SenderRole)} options={ROLES} />
        <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={vip} onChange={(e) => setVip(e.target.checked)} />VIP</label>
        <Button type="button" variant="outline" aria-label="Add sender" onClick={add} disabled={!value.trim()}><Plus />Add</Button>
      </div>
      {value.trim() && <p className="text-xs text-muted-foreground">Will be matched as: {KIND_LABEL[kind].toLowerCase()}.</p>}
      {senders.length > 0 && (
        <ul className="divide-y rounded-xl border bg-card shadow-xs" aria-label="Important senders">
          {senders.map((s, i) => (
            <li key={`${s.kind}:${s.value}`} className="flex flex-wrap items-center gap-2 px-3 py-2 text-sm">
              <span className="min-w-0 flex-1 break-all font-medium">{s.value}<span className="ml-2 text-xs font-normal text-muted-foreground">{KIND_LABEL[s.kind]}</span></span>
              <ToolbarSelect label={`Role of ${s.value}`} value={s.role} onChange={(e) => patch(i, { role: e.target.value as SenderRole })} options={ROLES} className="h-8 text-xs" />
              <button type="button" aria-pressed={s.vip} aria-label={`VIP: ${s.value}`} onClick={() => patch(i, { vip: !s.vip })}
                      className={cn("inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring", s.vip ? "border-amber-500/50 bg-amber-500/15 font-medium" : "text-muted-foreground hover:bg-accent")}>
                <Star className={cn("size-3", s.vip && "fill-amber-400 text-amber-400")} aria-hidden />VIP
              </button>
              <Button type="button" variant="ghost" size="icon-sm" aria-label={`Remove ${s.value}`} onClick={() => onChange(senders.filter((_, j) => j !== i))}><X /></Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
