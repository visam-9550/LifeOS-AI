"use client";

import { useState } from "react";
import { CheckCircle2, CircleX, UserCheck } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Field } from "@/components/finance/fields";
import { errorMessage, SectionCard, Spinner } from "@/components/finance/ui-states";
import { Quote } from "@/components/learning/mentor-shared";
import { analyzeJob, reviewResume } from "@/services/learning-mentor";
import type { JobAnalysis, JobSkill, ResumePoint, ResumeReview, SkillMatch } from "@/types/learning-mentor";

const MIN = 50;
const MAX = 12000;

const MATCH: Record<SkillMatch, { Icon: typeof CheckCircle2; label: string; color: string }> = {
  verified: { Icon: CheckCircle2, label: "Verified", color: "var(--viz-good)" },
  self_reported: { Icon: UserCheck, label: "Self-reported", color: "var(--viz-warning)" },
  missing: { Icon: CircleX, label: "Missing", color: "var(--viz-critical)" },
};

function Points({ title, items }: { title: string; items: ResumePoint[] }) {
  return (
    <section className="space-y-1.5" aria-label={title}>
      <h3 className="text-sm font-semibold">{title}</h3>
      {items.length === 0 ? <p className="text-sm text-muted-foreground">Nothing could be tied to your text.</p> : (
        <ul className="space-y-2 text-sm">{items.map((p, i) => (
          <li key={i}><p>{p.point}</p><Quote text={p.quote} verified />{p.suggestion && <p className="mt-1 text-muted-foreground">Try: {p.suggestion}</p>}</li>
        ))}</ul>
      )}
    </section>
  );
}

function Skills({ title, items }: { title: string; items: JobSkill[] }) {
  if (!items.length) return null;
  return (
    <section className="space-y-1.5" aria-label={title}>
      <h3 className="text-sm font-semibold">{title}</h3>
      <ul className="grid gap-1 sm:grid-cols-2">{items.map((s) => {
        const m = MATCH[s.status] ?? MATCH.missing;
        return <li key={s.skill} className="flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-sm"><span>{s.skill}</span><span className="inline-flex items-center gap-1 text-xs font-medium"><m.Icon className="size-3.5" style={{ color: m.color }} aria-hidden />{m.label}</span></li>;
      })}</ul>
    </section>
  );
}

export function ResumePanel({ role }: { role: string }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ResumeReview | null>(null);
  const tooShort = text.trim().length < MIN;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (tooShort || busy) return;
    setBusy(true);
    setError(null);
    try {
      setResult(await reviewResume(text, role));
      toast.success("Resume review ready.");
    } catch (err) {
      setError(errorMessage(err));
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SectionCard title="Resume review" description={`Paste your resume text to get feedback for ${role}. Contact details are removed before analysis.`}>
      <form onSubmit={(e) => void submit(e)} className="space-y-3">
        <Field id="rv-text" label="Resume text" hint={`${text.length} / ${MAX} characters · at least ${MIN}`}>
          <Textarea id="rv-text" rows={8} maxLength={MAX} value={text} onChange={(e) => setText(e.target.value)} className="rounded-lg border p-3" />
        </Field>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        <div className="flex items-center gap-3"><Button type="submit" disabled={busy || tooShort}>Review resume</Button>{busy && <Spinner label="Reviewing" />}</div>
      </form>
      {result && (
        <div className="space-y-4 border-t pt-4">
          <p className="text-sm">{result.summary}</p>
          <p className="text-sm"><span className="font-medium">Estimated alignment with {result.role}:</span> <span className="tabular-nums">{result.alignment_percent}%</span></p>
          <Points title="Strengths" items={result.strengths} />
          <Points title="Weaknesses" items={result.weaknesses} />
          {result.suggestions.length > 0 && <section aria-label="Suggestions" className="space-y-1"><h3 className="text-sm font-semibold">Suggestions</h3><ul className="list-disc space-y-1 pl-5 text-sm">{result.suggestions.map((s, i) => <li key={i}>{s}</li>)}</ul></section>}
          {result.missing_for_role.length > 0 && <section aria-label="Missing for the role" className="space-y-1"><h3 className="text-sm font-semibold">Missing for {result.role}</h3><ul className="list-disc space-y-1 pl-5 text-sm">{result.missing_for_role.map((s, i) => <li key={i}>{s}</li>)}</ul></section>}
          {result.dropped_unsupported > 0 && <p className="text-xs text-muted-foreground">{result.dropped_unsupported} point(s) were dropped because they could not be tied to a quote from your resume.</p>}
          <p role="note" className="rounded-lg bg-muted/50 p-3 text-xs text-muted-foreground">{result.note}</p>
        </div>
      )}
    </SectionCard>
  );
}

export function JobPanel({ role }: { role: string }) {
  const [text, setText] = useState("");
  const [withRole, setWithRole] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<JobAnalysis | null>(null);
  const tooShort = text.trim().length < MIN;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (tooShort || busy) return;
    setBusy(true);
    setError(null);
    try {
      setResult(await analyzeJob(text, withRole ? role : undefined));
      toast.success("Job analysis ready.");
    } catch (err) {
      setError(errorMessage(err));
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SectionCard title="Job description analysis" description="Paste a job posting to see which of its skills you have recorded.">
      <form onSubmit={(e) => void submit(e)} className="space-y-3">
        <Field id="jd-text" label="Job description" hint={`${text.length} / ${MAX} characters · at least ${MIN}`}>
          <Textarea id="jd-text" rows={8} maxLength={MAX} value={text} onChange={(e) => setText(e.target.value)} className="rounded-lg border p-3" />
        </Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={withRole} onChange={(e) => setWithRole(e.target.checked)} />Also compare with my alignment for {role}</label>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        <div className="flex items-center gap-3"><Button type="submit" disabled={busy || tooShort}>Analyze</Button>{busy && <Spinner label="Analyzing" />}</div>
      </form>
      {result && (
        <div className="space-y-4 border-t pt-4">
          <p className="text-sm font-medium">{result.title || "Role"}{result.seniority ? ` · ${result.seniority}` : ""}</p>
          <p className="text-sm">Skill coverage: <span className="font-semibold tabular-nums">{result.coverage_percent}%</span> <span className="text-xs text-muted-foreground">(self-reported skills count at half credit)</span></p>
          {result.role_alignment_percent != null && <p className="text-sm">Estimated alignment with {role}: <span className="tabular-nums">{result.role_alignment_percent}%</span></p>}
          <Skills title="Required skills" items={result.required} />
          <Skills title="Preferred skills" items={result.preferred} />
          {result.responsibilities.length > 0 && <section aria-label="Responsibilities" className="space-y-1"><h3 className="text-sm font-semibold">Responsibilities</h3><ul className="list-disc space-y-1 pl-5 text-sm">{result.responsibilities.map((s, i) => <li key={i}>{s}</li>)}</ul></section>}
          <p role="note" className="rounded-lg bg-muted/50 p-3 text-xs text-muted-foreground">{result.note}</p>
        </div>
      )}
    </SectionCard>
  );
}
