"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Notes, SectionCard, Spinner, errorMessage } from "@/components/finance/ui-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ApiError } from "@/services/api-client";
import { getAssessmentResults, submitAssessment } from "@/services/learning";
import type { Assessment, AssessmentResults } from "@/types/learning";

/** Answer sheet. Submitting is allowed once; a 409 (already submitted) loads the existing results instead of failing. */
export function AssessmentTake({ assessment: a, onResults, onCancel }: { assessment: Assessment; onResults: (r: AssessmentResults, alreadySubmitted: boolean) => void; onCancel: () => void }) {
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const answered = a.questions.filter((q) => (answers[q.id] ?? "").trim()).length;

  async function submit() {
    if (!answered) return setError("Answer at least one question before submitting.");
    setBusy(true);
    setError(null);
    try {
      const body = a.questions.filter((q) => (answers[q.id] ?? "").trim()).map((q) => ({ question_id: q.id, response: answers[q.id] }));
      onResults(await submitAssessment(a.id, body), false);
      toast.success("Assessment submitted");
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        try {
          onResults(await getAssessmentResults(a.id), true);
          toast.info("This assessment was already submitted. Showing the saved results.");
          return;
        } catch (inner) {
          setError(errorMessage(inner));
          return;
        }
      }
      setError(errorMessage(e));
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SectionCard title={`${a.skill} assessment`} description={`${a.level} level · ${a.questions.length} questions. You can submit once; skipped questions are not scored.`}>
      <Notes notes={[a.note]} />
      <ol className="space-y-5">
        {a.questions.map((q, i) => (
          <li key={q.id} className="space-y-2 rounded-xl border p-4 text-sm bg-card shadow-xs">
            <fieldset disabled={busy} className="space-y-2">
              <legend className="font-medium">{i + 1}. {q.text}</legend>
              <p className="flex flex-wrap gap-1.5"><Badge variant="outline">{q.type}</Badge><Badge variant="outline">{q.topic}</Badge><Badge variant="secondary">{q.difficulty}</Badge></p>
              {q.type === "mcq" && q.options.length > 0 ? (
                q.options.map((o) => (
                  <label key={o.key} className="flex cursor-pointer items-start gap-2">
                    <input type="radio" name={`q-${q.id}`} className="mt-1 size-4" checked={answers[q.id] === o.key} onChange={() => setAnswers((x) => ({ ...x, [q.id]: o.key }))} />
                    <span><span className="font-medium">{o.key}.</span> {o.text}</span>
                  </label>
                ))
              ) : (
                <div className="grid gap-1.5">
                  <Label htmlFor={`ans-${q.id}`}>Your answer to question {i + 1}</Label>
                  <Textarea id={`ans-${q.id}`} rows={q.type === "coding" ? 8 : 4} maxLength={6000} className={q.type === "coding" ? "font-mono text-xs" : undefined}
                            value={answers[q.id] ?? ""} onChange={(e) => setAnswers((x) => ({ ...x, [q.id]: e.target.value }))} />
                </div>
              )}
              {q.notice && <p className="text-xs text-muted-foreground">{q.notice}</p>}
            </fieldset>
          </li>
        ))}
      </ol>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={() => void submit()} disabled={busy}>Submit answers</Button>
        <Button variant="outline" onClick={onCancel} disabled={busy}>Back</Button>
        <span className="text-xs text-muted-foreground">{answered} of {a.questions.length} answered</span>
        {busy && <Spinner label="Grading your answers. Free-text answers are reviewed by a model, which can take a minute." />}
      </div>
    </SectionCard>
  );
}
