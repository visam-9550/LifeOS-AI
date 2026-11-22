"use client";

import { useState } from "react";
import { ArrowLeft } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { toast } from "sonner";
import { SelectField, TextField } from "@/components/finance/fields";
import { EmptyState, ErrorState, LoadingBlock, SectionCard, Spinner, errorMessage } from "@/components/finance/ui-states";
import { AssessmentResultsView } from "@/components/learning/assessments-results";
import { AssessmentTake } from "@/components/learning/assessments-take";
import { LEVEL_OPTIONS } from "@/components/learning/profile-setup";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useAsync } from "@/hooks/use-async";
import { dateTimeLabel, levelLabel } from "@/lib/learning-format";
import { isLevel } from "@/lib/learning-profile-input";
import { createAssessment, getAssessment, getAssessmentResults, listAssessments } from "@/services/learning";
import type { Assessment, AssessmentResults, Level, QuestionType } from "@/types/learning";

const TYPES: { value: QuestionType; label: string }[] = [
  { value: "mcq", label: "Multiple choice" }, { value: "conceptual", label: "Conceptual" }, { value: "coding", label: "Coding" }, { value: "practical", label: "Practical" },
];

type View = { kind: "home" } | { kind: "take"; assessment: Assessment } | { kind: "results"; results: AssessmentResults; already: boolean };

export function AssessmentsTab() {
  const [view, setView] = useState<View>({ kind: "home" });
  const history = useAsync((s) => listAssessments(s), []);
  const [opening, setOpening] = useState<string | null>(null);

  async function open(id: string, status: string) {
    setOpening(id);
    try {
      if (status === "submitted") setView({ kind: "results", results: await getAssessmentResults(id), already: false });
      else setView({ kind: "take", assessment: await getAssessment(id) });
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setOpening(null);
    }
  }
  const home = () => { setView({ kind: "home" }); history.reload(); };

  if (view.kind === "take") return <AssessmentTake assessment={view.assessment} onCancel={home} onResults={(results, already) => { setView({ kind: "results", results, already }); history.reload(); }} />;
  if (view.kind === "results") {
    return (
      <div className="space-y-4">
        <Button variant="ghost" size="sm" onClick={home}><ArrowLeft />All assessments</Button>
        {view.already && <p role="status" className="rounded-lg bg-muted/50 p-3 text-sm">This assessment was already submitted, so these are the saved results.</p>}
        <AssessmentResultsView r={view.results} />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <CreateForm onCreated={(assessment) => setView({ kind: "take", assessment })} />
      <SectionCard title="Assessment history" description="Open an unfinished assessment to continue, or a submitted one to see its results.">
        {history.error && <ErrorState error={history.error} onRetry={history.reload} />}
        {!history.data && history.loading && <LoadingBlock lines={2} label="Loading assessments" />}
        {history.data && history.data.items.length === 0 && <EmptyState title="No assessments yet" hint="Create one above to start building verified evidence for a skill." />}
        <ul className="divide-y">
          {(history.data?.items ?? []).map((a) => (
            <li key={a.id} className="flex flex-wrap items-center gap-3 py-3 text-sm">
              <div className="min-w-48 flex-1">
                <p className="font-medium">{a.skill} <span className="font-normal text-muted-foreground">({levelLabel(a.level)})</span></p>
                <p className="text-xs text-muted-foreground">{a.questions} questions · {dateTimeLabel(a.created_at)}</p>
              </div>
              <Badge variant={a.status === "submitted" ? "secondary" : "outline"}>{a.status === "submitted" ? "submitted" : "not submitted"}</Badge>
              {a.status === "submitted" && <span className="text-xs text-muted-foreground">{a.verified_level ? `Verified level: ${levelLabel(a.verified_level)}` : "No verified level yet"}</span>}
              <Button size="sm" variant="outline" disabled={opening === a.id} aria-label={`${a.status === "submitted" ? "View results of" : "Continue"} ${a.skill} assessment`} onClick={() => void open(a.id, a.status)}>
                {a.status === "submitted" ? "View results" : "Continue"}
              </Button>
            </li>
          ))}
        </ul>
      </SectionCard>
    </div>
  );
}

function CreateForm({ onCreated }: { onCreated: (a: Assessment) => void }) {
  const params = useSearchParams();
  const [skill, setSkill] = useState(params.get("skill") ?? "");
  const [level, setLevel] = useState<Level>("beginner");
  const [count, setCount] = useState("6");
  const [types, setTypes] = useState<QuestionType[]>(["mcq", "conceptual"]);
  const [topics, setTopics] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const n = Number(count);
    if (!skill.trim()) return setError("Enter the skill to assess.");
    if (!Number.isInteger(n) || n < 3 || n > 12) return setError("Choose between 3 and 12 questions.");
    if (!types.length) return setError("Choose at least one question type.");
    setBusy(true);
    setError(null);
    try {
      const a = await createAssessment({ skill: skill.trim(), level, count: n, types, ...(topics.trim() ? { topics: topics.trim() } : {}) });
      toast.success("Assessment ready");
      onCreated(a);
    } catch (err) {
      setError(errorMessage(err));
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SectionCard title="New assessment" description="AI-generated questions. A score is evidence about a skill, not proof of mastery. Generating takes up to a minute.">
      <form onSubmit={submit} className="grid gap-4" noValidate>
        <div className="grid gap-3 sm:grid-cols-3">
          <TextField id="as-skill" label="Skill" maxLength={60} value={skill} onChange={(e) => setSkill(e.target.value)} disabled={busy} />
          <SelectField id="as-level" label="Level" options={LEVEL_OPTIONS.slice(1)} value={level} onChange={(e) => isLevel(e.target.value) && setLevel(e.target.value)} disabled={busy} />
          <TextField id="as-count" label="Number of questions (3-12)" inputMode="numeric" value={count} onChange={(e) => setCount(e.target.value)} disabled={busy} />
        </div>
        <fieldset className="space-y-1.5" disabled={busy}>
          <legend className="text-sm font-medium">Question types</legend>
          <div className="flex flex-wrap gap-4">
            {TYPES.map((t) => (
              <label key={t.value} className="flex items-center gap-2 text-sm">
                <input type="checkbox" className="size-4" checked={types.includes(t.value)} onChange={(e) => setTypes((cur) => e.target.checked ? [...cur, t.value] : cur.filter((x) => x !== t.value))} />{t.label}
              </label>
            ))}
          </div>
        </fieldset>
        <TextField id="as-topics" label="Focus topics (optional)" hint="Separate with commas." maxLength={200} value={topics} onChange={(e) => setTopics(e.target.value)} disabled={busy} />
        {error && <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm"><p className="flex-1">{error}</p></div>}
        <div className="flex items-center gap-3">
          <Button type="submit" disabled={busy}>Create assessment</Button>
          {busy && <Spinner label="Generating questions" />}
        </div>
      </form>
    </SectionCard>
  );
}
