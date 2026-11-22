"use client";

import { useState } from "react";
import { Trash2, X } from "lucide-react";
import { SelectField, TextField } from "@/components/finance/fields";
import { EmptyState, SectionCard } from "@/components/finance/ui-states";
import { LEVEL_OPTIONS } from "@/components/learning/profile-setup";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { dateLabel } from "@/lib/money";
import { activityLabel, dateTimeLabel, splitList } from "@/lib/learning-format";
import { isLevel } from "@/lib/learning-profile-input";
import type { Profile, ProfilePatch } from "@/types/learning";

type Save = (patch: ProfilePatch, message: string) => Promise<boolean>;

export function ProfileDetails({ profile, save }: { profile: Profile; save: Save }) {
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <AboutYou profile={profile} save={save} />
      <Courses profile={profile} save={save} />
      <Projects profile={profile} save={save} />
      <History profile={profile} />
    </div>
  );
}

function AboutYou({ profile, save }: { profile: Profile; save: Save }) {
  const [roleText, setRoleText] = useState("");
  const [hours, setHours] = useState(profile.preferences.hours_per_week ? String(profile.preferences.hours_per_week) : "");
  const [style, setStyle] = useState(profile.preferences.learning_style ?? "");
  const [hoursError, setHoursError] = useState<string | null>(null);

  async function addRole(e: React.FormEvent) {
    e.preventDefault();
    const add = splitList(roleText);
    if (!add.length) return;
    const merged = [...profile.target_roles, ...add.filter((r) => !profile.target_roles.some((x) => x.toLowerCase() === r.toLowerCase()))];
    if (await save({ target_roles: merged }, "Target roles updated")) setRoleText("");
  }

  async function savePrefs(e: React.FormEvent) {
    e.preventDefault();
    const n = hours.trim() ? Number(hours) : null;
    if (n !== null && (!Number.isInteger(n) || n < 1 || n > 60)) return setHoursError("Hours per week must be a whole number from 1 to 60.");
    setHoursError(null);
    await save({ preferences: { hours_per_week: n, learning_style: style.trim() || null } }, "Preferences saved");
  }

  return (
    <SectionCard title="About you" description="Experience level, target roles and preferences. Everything can be changed or cleared.">
      <div className="flex items-end gap-2">
        <div className="w-52">
          <SelectField id="p-exp" label="Experience level" options={LEVEL_OPTIONS} value={profile.experience_level ?? ""}
                       onChange={(e) => isLevel(e.target.value) && void save({ experience_level: e.target.value }, "Experience level updated")} />
        </div>
        {profile.experience_level && <Button type="button" variant="ghost" size="sm" onClick={() => void save({ clear_experience_level: true }, "Experience level cleared")}>Clear</Button>}
      </div>

      <div className="space-y-2">
        <p className="text-sm font-medium">Target roles</p>
        {profile.target_roles.length === 0 ? <p className="text-sm text-muted-foreground">No target roles set.</p> : (
          <ul className="flex flex-wrap gap-2">
            {profile.target_roles.map((r) => (
              <li key={r}><Badge variant="secondary" className="gap-1">{r}
                <button type="button" aria-label={`Remove target role ${r}`} onClick={() => void save({ target_roles: profile.target_roles.filter((x) => x !== r) }, "Target role removed")}><X className="size-3" aria-hidden /></button></Badge></li>
            ))}
          </ul>
        )}
        <form onSubmit={addRole} className="flex items-end gap-2" aria-label="Add target roles">
          <div className="flex-1"><TextField id="p-role" label="Add target role" hint="Separate several with commas." value={roleText} onChange={(e) => setRoleText(e.target.value)} /></div>
          <Button type="submit" disabled={!roleText.trim()}>Add</Button>
        </form>
      </div>

      <form onSubmit={savePrefs} className="grid gap-3" aria-label="Preferences">
        <p className="text-sm font-medium">Preferences</p>
        <TextField id="p-hours" label="Hours per week" inputMode="numeric" error={hoursError ?? undefined} value={hours} onChange={(e) => setHours(e.target.value)} />
        <TextField id="p-style" label="Learning style (optional)" hint="Only set this if you know how you like to learn; nothing is assumed." maxLength={60} value={style} onChange={(e) => setStyle(e.target.value)} />
        <div><Button type="submit" variant="outline">Save preferences</Button></div>
      </form>
    </SectionCard>
  );
}

function Courses({ profile, save }: { profile: Profile; save: Save }) {
  const [title, setTitle] = useState("");
  const [date, setDate] = useState("");
  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (!title.trim()) return;
    if (await save({ add_courses: [{ title: title.trim(), ...(date ? { completed_on: date } : {}) }] }, "Course added")) { setTitle(""); setDate(""); }
  }
  return (
    <SectionCard title="Courses">
      {profile.courses.length === 0 ? <EmptyState title="No courses added" /> : (
        <ul className="divide-y text-sm">
          {profile.courses.map((c) => (
            <li key={c.id} className="flex items-center justify-between gap-2 py-2">
              <span>{c.title}{c.completed_on && <span className="text-muted-foreground"> · completed {dateLabel(c.completed_on)}</span>}</span>
              <Button type="button" size="icon" variant="ghost" aria-label={`Remove course ${c.title}`} onClick={() => void save({ remove_courses: [c.id] }, "Course removed")}><Trash2 /></Button>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={add} className="grid gap-3 sm:grid-cols-[1fr_10rem_auto] sm:items-end" aria-label="Add a course">
        <TextField id="c-title" label="Course title" maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} />
        <TextField id="c-date" label="Completed on (optional)" type="date" max={new Date().toISOString().slice(0, 10)} value={date} onChange={(e) => setDate(e.target.value)} />
        <Button type="submit" disabled={!title.trim()}>Add course</Button>
      </form>
    </SectionCard>
  );
}

function Projects({ profile, save }: { profile: Profile; save: Save }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [tech, setTech] = useState("");
  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    const ok = await save({ add_projects: [{ name: name.trim(), ...(description.trim() ? { description: description.trim() } : {}), technologies: splitList(tech) }] }, "Project added");
    if (ok) { setName(""); setDescription(""); setTech(""); }
  }
  return (
    <SectionCard title="Projects">
      {profile.projects.length === 0 ? <EmptyState title="No projects added" /> : (
        <ul className="divide-y text-sm">
          {profile.projects.map((p) => (
            <li key={p.id} className="flex items-start justify-between gap-2 py-2">
              <div className="space-y-1">
                <p className="font-medium">{p.name}</p>
                {p.description && <p className="text-muted-foreground">{p.description}</p>}
                {p.technologies.length > 0 && <p className="flex flex-wrap gap-1">{p.technologies.map((t) => <Badge key={t} variant="outline">{t}</Badge>)}</p>}
              </div>
              <Button type="button" size="icon" variant="ghost" aria-label={`Remove project ${p.name}`} onClick={() => void save({ remove_projects: [p.id] }, "Project removed")}><Trash2 /></Button>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={add} className="grid gap-3" aria-label="Add a project">
        <TextField id="pr-name" label="Project name" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        <TextField id="pr-desc" label="Description (optional)" maxLength={500} value={description} onChange={(e) => setDescription(e.target.value)} />
        <TextField id="pr-tech" label="Technologies (optional)" hint="Separate with commas." value={tech} onChange={(e) => setTech(e.target.value)} />
        <div><Button type="submit" disabled={!name.trim()}>Add project</Button></div>
      </form>
    </SectionCard>
  );
}

function History({ profile }: { profile: Profile }) {
  return (
    <SectionCard title="Change history" description="Most recent first. Shows what changed your profile, including assessment results.">
      {profile.history.length === 0 ? <EmptyState title="No changes recorded" /> : (
        <ol className="divide-y text-sm">
          {profile.history.map((h, i) => (
            <li key={`${h.at}-${i}`} className="space-y-0.5 py-2">
              <p><span className="font-medium">{activityLabel(h.kind)}</span>: {h.detail}</p>
              <time dateTime={h.at} className="text-xs text-muted-foreground">{dateTimeLabel(h.at)}</time>
            </li>
          ))}
        </ol>
      )}
    </SectionCard>
  );
}
