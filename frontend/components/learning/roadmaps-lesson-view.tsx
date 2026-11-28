"use client";

import { useState } from "react";
import { ArrowLeft, CheckCircle2, XCircle } from "lucide-react";
import { toast } from "sonner";
import { Meter } from "@/components/finance/charts/meter";
import { ErrorState, Notes, SectionCard, Spinner, errorMessage } from "@/components/finance/ui-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useAsync } from "@/hooks/use-async";
import { cleanAnswers } from "@/lib/learning-format";
import { completeLesson, getLesson } from "@/services/learning";
import type { Lesson, LessonComplete } from "@/types/learning";

function Text({ title, text }: { title: string; text: string }) {
  if (!text) return null;
  return <section className="space-y-1"><h3 className="font-semibold">{title}</h3><p className="whitespace-pre-wrap text-sm">{text}</p></section>;
}
function Items({ title, items, ordered }: { title: string; items: string[]; ordered?: boolean }) {
  if (!items.length) return null;
  const Tag = ordered ? "ol" : "ul";
  return <section className="space-y-1"><h3 className="font-semibold">{title}</h3><Tag className={`${ordered ? "list-decimal" : "list-disc"} space-y-1 pl-5 text-sm`}>{items.map((x, i) => <li key={`${i}-${x}`}>{x}</li>)}</Tag></section>;
}

export function LessonView({ lessonId, onBack }: { lessonId: string; onBack: () => void }) {
  const lesson = useAsync((s) => getLesson(lessonId, s), [lessonId]);
  return (
    <div className="space-y-6">
      <Button variant="ghost" size="sm" onClick={onBack}><ArrowLeft />Back to roadmap</Button>
      {lesson.error && <ErrorState error={lesson.error} onRetry={lesson.reload} />}
      {!lesson.data && !lesson.error && <div className="rounded-xl border p-6 bg-card shadow-xs"><Spinner label="Preparing your lesson. The first time you open a lesson it is generated, which can take up to a minute." /></div>}
      {lesson.data && <LessonBody key={lesson.data.id} lesson={lesson.data} />}
    </div>
  );
}

function LessonBody({ lesson: l }: { lesson: Lesson }) {
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<LessonComplete | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function complete() {
    setBusy(true);
    setError(null);
    try {
      const r = await completeLesson(l.id, cleanAnswers(answers));
      setResult(r);
      toast.success(r.already_completed ? "Lesson was already complete" : "Lesson marked complete");
    } catch (e) {
      setError(errorMessage(e));
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="space-y-6">
      <header className="space-y-2">
        <p className="text-sm text-muted-foreground">{l.module}</p>
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-xl font-semibold">{l.title}</h2>
          {(l.completed || result) && <Badge variant="accent"><CheckCircle2 className="size-3" aria-hidden />Completed</Badge>}
          <Badge variant="outline">origin: {l.origin}</Badge>
        </div>
        <Notes notes={[l.note]} />
      </header>

      <SectionCard title="Lesson">
        <div className="space-y-5">
          <Text title="Objective" text={l.objective} />
          <Text title="Explanation" text={l.explanation} />
          <Text title="Why it matters" text={l.why_it_matters} />
          <Text title="Use case" text={l.use_case} />
          <Text title="Workflow" text={l.workflow} />
          <Items title="Steps" items={l.steps} ordered />
          {l.code_examples.length > 0 && (
            <section className="space-y-3"><h3 className="font-semibold">Code examples</h3>
              {l.code_examples.map((c, i) => (
                <figure key={i} className="space-y-2">
                  <figcaption className="flex flex-wrap items-center gap-2 text-sm">{c.title && <span className="font-medium">{c.title}</span>}{c.language && <Badge variant="secondary">{c.language}</Badge>}<span className="text-xs text-muted-foreground">Not run by the platform</span></figcaption>
                  <pre className="overflow-x-auto rounded-lg bg-muted p-3 text-xs"><code>{c.code}</code></pre>
                  {c.explanation && <p className="text-sm text-muted-foreground">{c.explanation}</p>}
                </figure>
              ))}
            </section>
          )}
          {l.expected_output && <section className="space-y-1"><h3 className="font-semibold">Expected output</h3><pre className="overflow-x-auto rounded-lg bg-muted p-3 text-xs"><code>{l.expected_output}</code></pre></section>}
          <Items title="Common errors" items={l.common_errors} />
          <Text title="Debugging exercise" text={l.debugging_exercise} />
          <Text title="Assignment" text={l.assignment} />
          <Items title="Completion criteria" items={l.completion_criteria} />
        </div>
      </SectionCard>

      <SectionCard title="Knowledge check" description="Optional. Answer what you like, then mark the lesson complete to see the scored result.">
        {l.knowledge_check.length === 0 && <p className="text-sm text-muted-foreground">This lesson has no knowledge check.</p>}
        <div className="space-y-5">
          {l.knowledge_check.map((q) => (
            <fieldset key={q.number} disabled={busy || result !== null} className="space-y-2">
              <legend className="text-sm font-medium">{q.number}. {q.question}</legend>
              {q.options.map((o) => (
                <label key={o.key} className="flex cursor-pointer items-start gap-2 text-sm">
                  <input type="radio" name={`check-${q.number}`} className="mt-1 size-4" checked={answers[String(q.number)] === o.key} onChange={() => setAnswers((a) => ({ ...a, [String(q.number)]: o.key }))} />
                  <span><span className="font-medium">{o.key}.</span> {o.text}</span>
                </label>
              ))}
            </fieldset>
          ))}
        </div>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        {!result && (
          <div className="flex items-center gap-3">
            <Button onClick={() => void complete()} disabled={busy}>Mark lesson complete</Button>
            {busy && <Spinner label="Saving" />}
          </div>
        )}
        {result && <CompleteResult r={result} />}
      </SectionCard>
    </article>
  );
}

function CompleteResult({ r }: { r: LessonComplete }) {
  return (
    <div className="space-y-4" aria-live="polite">
      <p className="text-sm font-medium">{r.message}</p>
      <Meter label="Roadmap progress" percent={r.roadmap_percent} level={r.roadmap_percent >= 100 ? "done" : "ok"} figure="Updated after this lesson" />
      {r.check_percent !== null ? (
        <div className="space-y-3">
          <p className="text-sm">Knowledge check score: <strong>{r.check_percent}%</strong>{" "}
            {r.verified_by_check ? <Badge variant="accent">Counts as evidence</Badge> : <Badge variant="outline">Not counted as verification</Badge>}</p>
          <ol className="space-y-2" aria-label="Knowledge check results">
            {r.check_results.map((c) => (
              <li key={c.number} className="rounded-lg border p-3 text-sm">
                <p className="flex items-center gap-2 font-medium">
                  {c.correct ? <CheckCircle2 className="size-4" style={{ color: "var(--viz-good)" }} aria-hidden /> : <XCircle className="size-4" style={{ color: "var(--viz-critical)" }} aria-hidden />}
                  Question {c.number}: {c.correct ? "Correct" : "Incorrect"}
                </p>
                <p>Your answer: {c.your_answer}{!c.correct && <> · Correct answer: <strong>{c.correct_answer}</strong></>}</p>
                {c.explanation && <p className="text-muted-foreground">{c.explanation}</p>}
              </li>
            ))}
          </ol>
        </div>
      ) : <p className="text-sm text-muted-foreground">No knowledge check answers were submitted, so there is no score.</p>}
    </div>
  );
}
