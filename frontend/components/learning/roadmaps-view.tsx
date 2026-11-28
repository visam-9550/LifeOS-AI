"use client";

import { useState } from "react";
import { ArrowLeft, Archive, CheckCircle2, CircleDashed, CircleHelp, SkipForward, TriangleAlert, XCircle } from "lucide-react";
import { toast } from "sonner";
import { Meter } from "@/components/finance/charts/meter";
import { ErrorState, LoadingBlock, Notes, SectionCard, errorMessage } from "@/components/finance/ui-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useAsync } from "@/hooks/use-async";
import { dateTimeLabel, gapStatusLabel, levelLabel } from "@/lib/learning-format";
import { getRoadmap, patchRoadmap } from "@/services/learning";
import type { GapRow, LessonRef, Roadmap, RoadmapPatch, Schedule } from "@/types/learning";

const STATUS_ICON = { met: CheckCircle2, met_self_reported: CircleHelp, gap: TriangleAlert } as const;
const STATUS_COLOR = { met: "var(--viz-good)", met_self_reported: "var(--viz-warning)", gap: "var(--viz-critical)" } as const;

export function RoadmapView({ id, onBack, onOpenLesson }: { id: string; onBack: () => void; onOpenLesson: (lessonId: string) => void }) {
  const road = useAsync((s) => getRoadmap(id, s), [id]);
  const [busy, setBusy] = useState(false);

  async function patch(change: RoadmapPatch, message: string) {
    setBusy(true);
    try {
      await patchRoadmap(id, change);
      toast.success(message);
      road.reload();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <Button variant="ghost" size="sm" onClick={onBack}><ArrowLeft />All roadmaps</Button>
      {road.error && <ErrorState error={road.error} onRetry={road.reload} />}
      {!road.data && !road.error && <LoadingBlock lines={4} label="Loading roadmap" />}
      {road.data && <RoadmapBody r={road.data} busy={busy} patch={patch} onOpenLesson={onOpenLesson} />}
    </div>
  );
}

function RoadmapBody({ r, busy, patch, onOpenLesson }: { r: Roadmap; busy: boolean; patch: (c: RoadmapPatch, m: string) => Promise<void>; onOpenLesson: (id: string) => void }) {
  const readOnly = r.status === "superseded";
  const p = r.progress;
  return (
    <div className="space-y-6">
      <header className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-xl font-semibold">{r.topic}</h2>
          <Badge variant="outline">Version {r.version}</Badge>
          <Badge variant="outline">{levelLabel(r.level)}</Badge>
          {readOnly && <Badge variant="secondary">Superseded: read-only</Badge>}
          {r.status === "archived" && <Badge variant="secondary">Archived</Badge>}
        </div>
        {readOnly && <p className="text-sm text-muted-foreground">A newer version of this roadmap exists. This one is kept for reference and cannot be changed.</p>}
        <p className="text-sm">{r.summary}</p>
        <p className="text-xs text-muted-foreground">Created {dateTimeLabel(r.created_at)} · origin: {r.origin}</p>
        <Notes notes={[r.note]} />
      </header>

      <SectionCard title="Progress" description="Computed by the server from the lessons you completed.">
        <Meter label="Roadmap progress" percent={p.percent} level={p.percent >= 100 ? "done" : "ok"}
               figure={`${p.lessons_done} of ${p.lessons_total} lessons · ${p.modules_done} of ${p.modules_total} modules${p.lessons_skipped ? ` · ${p.lessons_skipped} skipped` : ""}`} />
      </SectionCard>

      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard title="Required skills">
          {r.required_skills.length === 0 ? <p className="text-sm text-muted-foreground">No required skills listed.</p> : (
            <ul className="flex flex-wrap gap-2">{r.required_skills.map((s) => <li key={s.name}><Badge variant="secondary">{s.name}: {levelLabel(s.target_level)}</Badge></li>)}</ul>
          )}
        </SectionCard>
        <ScheduleCard s={r.schedule} />
      </div>

      <GapTable rows={r.gap_analysis} />

      <SectionCard title="Phases, modules and lessons">
        <div className="space-y-5">
          {r.phases.map((ph) => (
            <section key={ph.id} aria-label={ph.title} className="space-y-3">
              <h3 className="font-semibold">{ph.title}</h3>
              {ph.modules.map((m) => (
                <details key={m.id} className="rounded-xl border p-4 bg-card shadow-xs" open>
                  <summary className="flex cursor-pointer flex-wrap items-center gap-2 font-medium">
                    {m.title}{m.completed && <Badge variant="accent"><CheckCircle2 className="size-3" aria-hidden />Module completed</Badge>}
                  </summary>
                  <div className="mt-3 space-y-3 text-sm">
                    {m.prerequisites.length > 0 && <List title="Prerequisites" items={m.prerequisites} />}
                    {m.objectives.length > 0 && <List title="Objectives" items={m.objectives} />}
                    <ul className="divide-y rounded-lg border" aria-label={`Lessons in ${m.title}`}>
                      {m.lessons.map((l) => <LessonRow key={l.id} lesson={l} readOnly={readOnly} busy={busy} onOpen={() => onOpenLesson(l.id)}
                                                       onSkip={() => void patch(l.skipped ? { unskip_lessons: [l.id] } : { skip_lessons: [l.id] }, l.skipped ? "Lesson restored" : "Lesson skipped")} />)}
                    </ul>
                    {m.exercises.length > 0 && <List title="Exercises" items={m.exercises} />}
                    {m.project && <p><span className="font-medium">Project: </span>{m.project}</p>}
                    {m.completion_criteria.length > 0 && <List title="Completion criteria" items={m.completion_criteria} />}
                  </div>
                </details>
              ))}
            </section>
          ))}
        </div>
      </SectionCard>

      {!readOnly && <NotesAndArchive r={r} busy={busy} patch={patch} />}
      {readOnly && r.notes && <SectionCard title="Your notes"><p className="whitespace-pre-wrap text-sm">{r.notes}</p></SectionCard>}
    </div>
  );
}

function List({ title, items }: { title: string; items: string[] }) {
  return (
    <div>
      <p className="font-medium">{title}</p>
      <ul className="list-disc space-y-0.5 pl-5 text-muted-foreground">{items.map((x) => <li key={x}>{x}</li>)}</ul>
    </div>
  );
}

function LessonRow({ lesson: l, readOnly, busy, onOpen, onSkip }: { lesson: LessonRef; readOnly: boolean; busy: boolean; onOpen: () => void; onSkip: () => void }) {
  const state = l.completed ? { Icon: CheckCircle2, text: "Completed", color: "var(--viz-good)" } : l.skipped ? { Icon: SkipForward, text: "Skipped", color: "var(--viz-muted)" } : { Icon: CircleDashed, text: "Not started", color: "var(--viz-muted)" };
  return (
    <li className="flex flex-wrap items-center gap-3 p-3">
      <span className="flex w-28 shrink-0 items-center gap-1.5 text-xs font-medium"><state.Icon className="size-4" style={{ color: state.color }} aria-hidden />{state.text}</span>
      <div className="min-w-48 flex-1">
        <p className={l.skipped ? "text-muted-foreground line-through" : "font-medium"}>{l.title}</p>
        <p className="text-xs text-muted-foreground">{l.estimated_minutes} min{l.concepts.length ? ` · ${l.concepts.join(", ")}` : ""}</p>
      </div>
      <div className="flex gap-2">
        <Button size="sm" variant="outline" onClick={onOpen} aria-label={`Open lesson ${l.title}`}>Open</Button>
        {!readOnly && !l.completed && <Button size="sm" variant="ghost" disabled={busy} onClick={onSkip} aria-label={`${l.skipped ? "Unskip" : "Skip"} lesson ${l.title}`}>{l.skipped ? "Unskip" : "Skip"}</Button>}
      </div>
    </li>
  );
}

function ScheduleCard({ s }: { s: Schedule }) {
  const fit = s.fits_target === null ? { Icon: CircleHelp, text: "Not enough information to say whether this fits your target date", color: "var(--viz-muted)" }
    : s.fits_target ? { Icon: CheckCircle2, text: "Fits your target date", color: "var(--viz-good)" } : { Icon: XCircle, text: "Does not fit your target date", color: "var(--viz-critical)" };
  return (
    <SectionCard title="Schedule" description="An estimate from lesson durations and your weekly hours.">
      <dl className="grid grid-cols-2 gap-3 text-sm">
        <div><dt className="text-xs text-muted-foreground">Total study time</dt><dd className="font-semibold tabular-nums">{s.total_hours} h</dd></div>
        <div><dt className="text-xs text-muted-foreground">Hours per week</dt><dd className="font-semibold tabular-nums">{s.weekly_hours ?? "not set"}</dd></div>
        <div><dt className="text-xs text-muted-foreground">Weeks needed</dt><dd className="font-semibold tabular-nums">{s.weeks_needed ?? "unknown"}</dd></div>
        <div><dt className="text-xs text-muted-foreground">Weeks available</dt><dd className="font-semibold tabular-nums">{s.weeks_available ?? "no target date"}</dd></div>
      </dl>
      <p className="flex items-center gap-2 text-sm font-medium"><fit.Icon className="size-4 shrink-0" style={{ color: fit.color }} aria-hidden />{fit.text}</p>
      <p className="text-xs text-muted-foreground">{s.note}</p>
    </SectionCard>
  );
}

function GapTable({ rows }: { rows: GapRow[] }) {
  return (
    <SectionCard title="Gap analysis" description="Your current level against what this roadmap needs. A level you reported yourself is not counted as verified.">
      {rows.length === 0 ? <p className="text-sm text-muted-foreground">No skill comparison available.</p> : (
        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full text-sm">
            <caption className="sr-only">Gap analysis per required skill</caption>
            <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
              <tr><th scope="col" className="px-3 py-2">Skill</th><th scope="col" className="px-3 py-2">Target</th><th scope="col" className="px-3 py-2">Current</th><th scope="col" className="px-3 py-2">Status</th><th scope="col" className="px-3 py-2 text-right">Steps to target</th></tr>
            </thead>
            <tbody className="divide-y">
              {rows.map((g) => {
                const Icon = STATUS_ICON[g.status] ?? TriangleAlert;
                return (
                  <tr key={g.skill}>
                    <th scope="row" className="px-3 py-2 text-left font-medium">{g.skill}</th>
                    <td className="px-3 py-2">{levelLabel(g.target_level)}</td>
                    <td className="px-3 py-2">{g.current_level ? `${levelLabel(g.current_level)} (${g.source === "verified" ? "verified" : "self-reported"})` : "No level recorded"}</td>
                    <td className="px-3 py-2"><span className="flex items-center gap-1.5 font-medium"><Icon className="size-4" style={{ color: STATUS_COLOR[g.status] }} aria-hidden />{gapStatusLabel(g.status)}</span></td>
                    <td className="px-3 py-2 text-right tabular-nums">{g.steps_to_target}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </SectionCard>
  );
}

function NotesAndArchive({ r, busy, patch }: { r: Roadmap; busy: boolean; patch: (c: RoadmapPatch, m: string) => Promise<void> }) {
  const [notes, setNotes] = useState(r.notes);
  const archived = r.status === "archived";
  return (
    <SectionCard title="Your notes and status">
      <div className="grid gap-1.5">
        <Label htmlFor="rm-notes">Notes</Label>
        <Textarea id="rm-notes" rows={3} maxLength={1000} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </div>
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" disabled={busy || notes === r.notes} onClick={() => void patch({ notes }, "Notes saved")}>Save notes</Button>
        <Button variant="ghost" disabled={busy} onClick={() => void patch({ archived: !archived }, archived ? "Roadmap restored" : "Roadmap archived")}><Archive />{archived ? "Restore roadmap" : "Archive roadmap"}</Button>
      </div>
    </SectionCard>
  );
}
