"use client";

import { useState } from "react";
import { ArrowLeft, Plus } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { SelectField, TextField } from "@/components/finance/fields";
import { Meter } from "@/components/finance/charts/meter";
import { EmptyState, ErrorState, errorMessage, LoadingBlock, Notes, SectionCard, Spinner } from "@/components/finance/ui-states";
import { ReviewDialog } from "@/components/learning/projects-review-dialog";
import { useAsync } from "@/hooks/use-async";
import { createProject, getProject, listProjects, patchMilestone } from "@/services/learning-mentor";
import type { Level, Milestone, MilestoneStatus, Project } from "@/types/learning-mentor";

const LEVELS = [{ value: "beginner", label: "Beginner" }, { value: "intermediate", label: "Intermediate" }, { value: "advanced", label: "Advanced" }];
const STATUSES = [{ value: "todo", label: "To do" }, { value: "in_progress", label: "In progress" }, { value: "done", label: "Done" }];

function Bullets({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return <section className="space-y-1" aria-label={title}><h3 className="text-sm font-semibold">{title}</h3><ul className="list-disc space-y-1 pl-5 text-sm">{items.map((t, i) => <li key={i}>{t}</li>)}</ul></section>;
}
function Text({ title, text }: { title: string; text: string }) {
  if (!text) return null;
  return <section className="space-y-1" aria-label={title}><h3 className="text-sm font-semibold">{title}</h3><p className="whitespace-pre-wrap text-sm">{text}</p></section>;
}

function MilestoneRow({ project, ms, onUpdated }: { project: Project; ms: Milestone; onUpdated: (p: Project) => void }) {
  const [notes, setNotes] = useState(ms.notes);
  const [busy, setBusy] = useState(false);
  const [review, setReview] = useState(false);
  const dirty = notes !== ms.notes;

  async function save(patch: { status?: MilestoneStatus; notes?: string }) {
    setBusy(true);
    try {
      onUpdated(await patchMilestone(project.id, ms.id, patch));
      toast.success("Milestone updated.");
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="space-y-2 rounded-lg border p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-medium">{ms.title}</p>
          {ms.deliverable && <p className="text-xs text-muted-foreground">Deliverable: {ms.deliverable}</p>}
        </div>
        <select aria-label={`Status of ${ms.title}`} value={ms.status} disabled={busy} onChange={(e) => void save({ status: e.target.value as MilestoneStatus })}
                className="h-9 rounded-lg border border-input bg-transparent px-2 text-sm">
          {STATUSES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
        </select>
      </div>
      {ms.tasks.length > 0 && <ul className="list-disc space-y-0.5 pl-5 text-sm">{ms.tasks.map((t, i) => <li key={i}>{t}</li>)}</ul>}
      <div className="flex flex-wrap items-center gap-2">
        <Input aria-label={`Notes for ${ms.title}`} value={notes} maxLength={1000} onChange={(e) => setNotes(e.target.value)} placeholder="Notes" className="min-w-48 flex-1" />
        <Button type="button" variant="outline" size="sm" disabled={busy || !dirty} onClick={() => void save({ notes })}>Save notes</Button>
        <Button type="button" size="sm" onClick={() => setReview(true)}>Review my work</Button>
        {ms.reviews > 0 && <span className="text-xs text-muted-foreground">{ms.reviews} review{ms.reviews === 1 ? "" : "s"} so far</span>}
      </div>
      {review && <ReviewDialog projectId={project.id} milestone={ms} onClose={() => setReview(false)} />}
    </li>
  );
}

function ProjectDetail({ id, onBack }: { id: string; onBack: () => void }) {
  const state = useAsync((s) => getProject(id, s), [id]);
  const [override, setOverride] = useState<Project | null>(null);
  const project = override?.id === id ? override : state.data;

  if (!project) return state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : <LoadingBlock label="Loading project" />;
  return (
    <div className="space-y-5">
      <Button type="button" variant="ghost" size="sm" onClick={onBack}><ArrowLeft />All projects</Button>
      <SectionCard title={project.title} description={`${project.topic} · ${project.level}`} actions={<Badge variant="outline">AI-generated plan</Badge>}>
        <Meter label="Progress" percent={project.progress_percent} level={project.progress_percent >= 100 ? "done" : "ok"}
               figure={`${project.milestones_done} of ${project.milestones.length} milestones done`} />
        <Notes notes={[project.note]} />
        <Text title="Problem statement" text={project.problem_statement} />
        <Bullets title="Learning outcomes" items={project.learning_outcomes} />
        <Bullets title="Prerequisites" items={project.prerequisites} />
        {project.tech_stack.length > 0 && <section className="space-y-1" aria-label="Tech stack"><h3 className="text-sm font-semibold">Tech stack</h3>
          <div className="flex flex-wrap gap-1.5">{project.tech_stack.map((t, i) => <Badge key={i} variant="secondary">{t}</Badge>)}</div></section>}
        <Bullets title="Requirements" items={project.requirements} />
        <Text title="Architecture" text={project.architecture} />
      </SectionCard>

      <SectionCard title="Milestones" description="Progress counts only milestones you mark done. Reviews never change a status.">
        {project.milestones.length === 0 ? <EmptyState title="No milestones" /> : (
          <ul className="space-y-3">{project.milestones.map((m) => <MilestoneRow key={m.id} project={project} ms={m} onUpdated={(p) => setOverride(p)} />)}</ul>
        )}
      </SectionCard>

      {(project.code_examples.length > 0 || project.testing || project.deployment || project.evaluation_criteria.length > 0) && (
        <SectionCard title="Examples, testing and evaluation">
          {project.code_examples.map((c, i) => (
            <section key={i} className="space-y-1" aria-label={c.title || `Example ${i + 1}`}>
              <h3 className="text-sm font-semibold">{c.title || `Example ${i + 1}`}{c.language ? ` (${c.language})` : ""} <span className="font-normal text-muted-foreground">· not run</span></h3>
              <pre className="overflow-x-auto rounded-lg bg-muted p-3 text-xs"><code>{c.code}</code></pre>
              {c.explanation && <p className="text-sm text-muted-foreground">{c.explanation}</p>}
            </section>
          ))}
          <Text title="Testing" text={project.testing} />
          <Text title="Deployment" text={project.deployment} />
          <Bullets title="Evaluation criteria" items={project.evaluation_criteria} />
        </SectionCard>
      )}
    </div>
  );
}

export function ProjectsTab() {
  const list = useAsync((s) => listProjects(s), []);
  const [topic, setTopic] = useState("");
  const [level, setLevel] = useState<Level>("beginner");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (!topic.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      const p = await createProject({ topic: topic.trim(), level });
      toast.success("Project plan created.");
      setTopic("");
      list.reload();
      setSelected(p.id);
    } catch (err) {
      setError(errorMessage(err));
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  if (selected) return <ProjectDetail id={selected} onBack={() => { setSelected(null); list.reload(); }} />;

  return (
    <div className="space-y-6">
      <SectionCard title="New practical project" description="An AI drafts a project plan with milestones for a topic and level. Code samples in it are not run.">
        <form onSubmit={(e) => void create(e)} className="flex flex-wrap items-end gap-3">
          <div className="min-w-56 flex-1"><TextField id="pj-topic" label="Topic" value={topic} maxLength={120} onChange={(e) => setTopic(e.target.value)} placeholder="e.g. REST API with FastAPI" /></div>
          <div className="w-44"><SelectField id="pj-level" label="Level" options={LEVELS} value={level} onChange={(e) => setLevel(e.target.value as Level)} /></div>
          <Button type="submit" disabled={busy || !topic.trim()}><Plus />Create project</Button>
          {busy && <Spinner label="Drafting the plan (can take up to a minute)" />}
        </form>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      </SectionCard>

      <SectionCard title="Your projects">
        {list.loading && !list.data ? <LoadingBlock label="Loading projects" /> : list.error ? <ErrorState error={list.error} onRetry={list.reload} />
          : (list.data?.items.length ?? 0) === 0 ? <EmptyState title="No projects yet" hint="Create one above to get a plan with milestones." />
          : <ul className="grid gap-4 sm:grid-cols-2">{list.data!.items.map((p) => (
            <li key={p.id} className="space-y-3 rounded-xl border p-4 bg-card shadow-xs">
              <div><p className="font-medium">{p.title}</p><p className="text-xs text-muted-foreground">{p.topic} · {p.level}</p></div>
              <Meter label="Progress" percent={p.progress_percent} level={p.progress_percent >= 100 ? "done" : "ok"} figure={`${p.milestones_done} of ${p.milestones.length} milestones done`} />
              <Button type="button" variant="outline" size="sm" onClick={() => setSelected(p.id)}>Open<span className="sr-only">: {p.title}</span></Button>
            </li>
          ))}</ul>}
      </SectionCard>
    </div>
  );
}
