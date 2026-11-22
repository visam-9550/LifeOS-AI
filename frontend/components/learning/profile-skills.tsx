"use client";

import { useState } from "react";
import { ChevronDown, ChevronRight, Trash2 } from "lucide-react";
import { SelectField, TextField } from "@/components/finance/fields";
import { EmptyState, SectionCard } from "@/components/finance/ui-states";
import { LEVEL_OPTIONS } from "@/components/learning/profile-setup";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { dateTimeLabel, levelLabel } from "@/lib/learning-format";
import { isLevel } from "@/lib/learning-profile-input";
import type { ProfilePatch, SkillItem } from "@/types/learning";

type Save = (patch: ProfilePatch, message: string) => Promise<boolean>;

/** Self-reported and verified levels live in separate columns: a verified level exists only when assessments gave enough evidence. */
export function ProfileSkills({ skills, save }: { skills: SkillItem[]; save: Save }) {
  const [name, setName] = useState("");
  const [level, setLevel] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    if (await save({ skills: [{ name: name.trim(), ...(isLevel(level) ? { level } : {}) }] }, "Skill saved")) { setName(""); setLevel(""); }
  }

  return (
    <SectionCard title="Skills" description="Your own estimate and the level verified by assessments are different things and are shown in separate columns.">
      {skills.length === 0 ? <EmptyState title="No skills yet" hint="Add a skill below. Levels are optional." /> : (
        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full text-sm">
            <caption className="sr-only">Skills with self-reported and verified levels</caption>
            <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
              <tr><th scope="col" className="px-3 py-2">Skill</th><th scope="col" className="px-3 py-2">Self-reported level</th><th scope="col" className="px-3 py-2">Verified level</th><th scope="col" className="px-3 py-2"><span className="sr-only">Actions</span></th></tr>
            </thead>
            <tbody className="divide-y">
              {skills.map((s) => (
                <SkillRow key={s.name} skill={s} expanded={open === s.name} onToggle={() => setOpen(open === s.name ? null : s.name)} save={save} />
              ))}
            </tbody>
          </table>
        </div>
      )}
      <form onSubmit={add} className="flex flex-wrap items-end gap-3" aria-label="Add or update a skill">
        <div className="min-w-48 flex-1"><TextField id="skill-name" label="Skill" maxLength={60} value={name} onChange={(e) => setName(e.target.value)} /></div>
        <div className="w-44"><SelectField id="skill-level" label="Self-reported level" options={LEVEL_OPTIONS} value={level} onChange={(e) => setLevel(e.target.value)} /></div>
        <Button type="submit" disabled={!name.trim()}>Add or update skill</Button>
      </form>
    </SectionCard>
  );
}

function SkillRow({ skill: s, expanded, onToggle, save }: { skill: SkillItem; expanded: boolean; onToggle: () => void; save: Save }) {
  const history = [...s.level_history].reverse();
  return (
    <>
      <tr>
        <th scope="row" className="px-3 py-2 text-left font-medium">{s.name}</th>
        <td className="px-3 py-2">
          <select aria-label={`Self-reported level for ${s.name}`} value={s.self_reported_level ?? ""} className="h-8 rounded-md border border-input bg-transparent px-2 text-sm"
                  onChange={(e) => isLevel(e.target.value) && void save({ skills: [{ name: s.name, level: e.target.value }] }, "Level updated")}>
            <option value="" disabled>Not set</option>
            {LEVEL_OPTIONS.slice(1).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
          <p className="mt-0.5 text-xs text-muted-foreground">Self-reported</p>
        </td>
        <td className="px-3 py-2">
          {s.verified && s.verified_level ? (
            <div className="space-y-0.5">
              <Badge variant="accent">Verified: {levelLabel(s.verified_level)}</Badge>
              <p className="text-xs text-muted-foreground">{s.evidence_count} piece{s.evidence_count === 1 ? "" : "s"} of evidence{s.last_assessed_at ? ` · assessed ${dateTimeLabel(s.last_assessed_at)}` : ""}</p>
            </div>
          ) : (
            <p className="text-xs text-muted-foreground">Not enough evidence{s.evidence_count > 0 ? ` (${s.evidence_count} so far)` : ""}</p>
          )}
          {history.length > 0 && (
            <button type="button" aria-expanded={expanded} onClick={onToggle} className="mt-1 flex items-center gap-1 text-xs underline-offset-2 hover:underline">
              {expanded ? <ChevronDown className="size-3" aria-hidden /> : <ChevronRight className="size-3" aria-hidden />}Level history ({history.length})
            </button>
          )}
        </td>
        <td className="px-3 py-2 text-right">
          <Button type="button" size="icon" variant="ghost" aria-label={`Remove ${s.name}`} onClick={() => void save({ remove_skills: [s.name] }, "Skill removed")}><Trash2 /></Button>
        </td>
      </tr>
      {expanded && (
        <tr>
          <td colSpan={4} className="bg-muted/30 px-3 py-2">
            <ul className="space-y-1 text-xs" aria-label={`Verified level history for ${s.name}`}>
              {history.map((h, i) => <li key={`${h.at}-${i}`}>{dateTimeLabel(h.at)}: verified level {levelLabel(h.level)}{h.evidence_count !== undefined ? ` from ${h.evidence_count} evidence` : ""}{h.confidence ? ` (${h.confidence} confidence)` : ""}</li>)}
            </ul>
          </td>
        </tr>
      )}
    </>
  );
}
