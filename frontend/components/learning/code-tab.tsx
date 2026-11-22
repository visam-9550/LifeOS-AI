"use client";

import { useState } from "react";
import { Info, OctagonAlert, Play, TriangleAlert } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { CodeView } from "@/components/learning/code-view";
import { formatDate, ScoreBars } from "@/components/learning/mentor-shared";
import { Field, TextField } from "@/components/finance/fields";
import { EmptyState, ErrorState, errorMessage, LoadingBlock, Notes, SectionCard, Spinner } from "@/components/finance/ui-states";
import { useAsync } from "@/hooks/use-async";
import { titleCase } from "@/lib/learning-mentor-text";
import { getCodeReview, listCodeReviews, reviewCode } from "@/services/learning-mentor";
import type { CodeReview, Severity } from "@/types/learning-mentor";

const SEVERITY = {
  info: { Icon: Info, label: "Info" },
  warning: { Icon: TriangleAlert, label: "Warning" },
  error: { Icon: OctagonAlert, label: "Error" },
} as const;

const MAX_CODE = 20000;

function Review({ review, code, line, onLine }: { review: CodeReview; code?: string; line: number | null; onLine: (n: number | null) => void }) {
  const c = review.complexity ?? {};
  return (
    <div className="space-y-5">
      <div role="note" className="rounded-lg border-2 border-dashed p-3 text-sm">
        <p className="font-semibold">{review.executed ? "Code was run in a sandbox" : "Not run"}</p>
        <p className="text-muted-foreground">{review.note}</p>
        {!review.executed && <p className="mt-1 text-muted-foreground">This review is a read-through only. Nothing here shows that the code works or passes any test.</p>}
      </div>

      <p className="text-sm">{review.summary}</p>
      {review.overall != null && <p className="text-sm"><span className="font-medium">Overall:</span> <span className="tabular-nums">{review.overall} / 5</span> <span className="text-xs text-muted-foreground">(average of the six category scores)</span></p>}
      <ScoreBars caption="Category scores out of 5" rows={review.scores.map((s) => ({ label: s.category, score: s.score, reason: s.reason }))} />

      {code && <CodeView code={code} highlight={line} />}
      {!code && review.findings.some((f) => f.line) && <p className="text-xs text-muted-foreground">The submitted code is not stored with past reviews, so line references cannot be highlighted here.</p>}

      <section className="space-y-2" aria-label="Findings">
        <h3 className="text-sm font-semibold">Findings</h3>
        {review.findings.length === 0 ? <p className="text-sm text-muted-foreground">No findings were reported.</p> : (
          <ul className="space-y-2">
            {review.findings.map((f, i) => {
              const s = SEVERITY[f.severity as Severity] ?? SEVERITY.info;
              return (
                <li key={i} className="space-y-1 rounded-lg border p-3 text-sm">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="inline-flex items-center gap-1 font-semibold"><s.Icon className="size-3.5" aria-hidden />{s.label}</span>
                    <span className="text-muted-foreground">{titleCase(f.category)}</span>
                    {f.line != null && (code
                      ? <button type="button" onClick={() => onLine(line === f.line ? null : f.line)} aria-pressed={line === f.line} className="rounded border px-1.5 py-0.5 hover:bg-accent">Line {f.line}</button>
                      : <span className="text-muted-foreground">Line {f.line}</span>)}
                  </div>
                  <p>{f.message}</p>
                  {f.suggestion && <p className="text-muted-foreground">Suggestion: {f.suggestion}</p>}
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {(c.time || c.space || c.notes) && (
        <section className="space-y-1 text-sm" aria-label="Complexity">
          <h3 className="font-semibold">Complexity (estimated)</h3>
          {c.time && <p>Time: {c.time}</p>}
          {c.space && <p>Space: {c.space}</p>}
          {c.notes && <p className="text-muted-foreground">{c.notes}</p>}
        </section>
      )}

      {review.suggested_tests.length > 0 && (
        <section className="space-y-2" aria-label="Suggested tests">
          <h3 className="text-sm font-semibold">Suggested tests <span className="font-normal text-muted-foreground">(suggested: not run)</span></h3>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-xs text-muted-foreground"><th scope="col" className="py-1 pr-3 font-medium">Case</th><th scope="col" className="py-1 pr-3 font-medium">Input</th><th scope="col" className="py-1 font-medium">Expected</th></tr></thead>
              <tbody>{review.suggested_tests.map((t, i) => (
                <tr key={i} className="border-t align-top"><th scope="row" className="py-1.5 pr-3 text-left font-medium">{t.name}</th><td className="py-1.5 pr-3 font-mono text-xs">{t.input}</td><td className="py-1.5 font-mono text-xs">{t.expected}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </section>
      )}

      {review.hints.length > 0 && <List title="Hints" items={review.hints} />}
      {review.refactoring.length > 0 && <List title="Refactoring ideas" items={review.refactoring} />}
    </div>
  );
}

function List({ title, items }: { title: string; items: string[] }) {
  return (
    <section className="space-y-1" aria-label={title}>
      <h3 className="text-sm font-semibold">{title}</h3>
      <ul className="list-disc space-y-1 pl-5 text-sm">{items.map((t, i) => <li key={i}>{t}</li>)}</ul>
    </section>
  );
}

export function CodeTab() {
  const [language, setLanguage] = useState("");
  const [task, setTask] = useState("");
  const [focus, setFocus] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [current, setCurrent] = useState<{ review: CodeReview; code?: string } | null>(null);
  const [line, setLine] = useState<number | null>(null);
  const [opening, setOpening] = useState(false);
  const history = useAsync((s) => listCodeReviews(s), []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!code.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      const review = await reviewCode({ code, language: language.trim(), ...(task.trim() ? { task: task.trim() } : {}), ...(focus.trim() ? { focus: focus.trim() } : {}) });
      setCurrent({ review, code });
      setLine(null);
      toast.success("Review ready. Remember: the code was not run.");
      history.reload();
    } catch (err) {
      setError(errorMessage(err));
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function open(id: string) {
    setOpening(true);
    setError(null);
    try {
      setCurrent({ review: await getCodeReview(id) });
      setLine(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setOpening(false);
    }
  }

  const lineCount = code ? code.split("\n").length : 0;
  return (
    <div className="space-y-6">
      <SectionCard title="Coding mentor" description="Paste code for a read-through review. It is read by an AI model and never executed.">
        <form onSubmit={(e) => void submit(e)} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <TextField id="cr-lang" label="Language" value={language} maxLength={30} onChange={(e) => setLanguage(e.target.value)} placeholder="python" />
            <TextField id="cr-task" label="Task (optional)" value={task} maxLength={1000} onChange={(e) => setTask(e.target.value)} placeholder="What should it do?" />
            <TextField id="cr-focus" label="Focus (optional)" value={focus} maxLength={200} onChange={(e) => setFocus(e.target.value)} placeholder="e.g. security" />
          </div>
          <Field id="cr-code" label="Code" hint={`${code.length} / ${MAX_CODE} characters · ${lineCount} line${lineCount === 1 ? "" : "s"}`}>
            <Textarea id="cr-code" value={code} onChange={(e) => setCode(e.target.value)} rows={12} maxLength={MAX_CODE} spellCheck={false} wrap="off"
                      className="rounded-lg border p-3 font-mono text-xs" placeholder="Paste your code here" />
          </Field>
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <div className="flex items-center gap-3">
            <Button type="submit" disabled={busy || !code.trim()}><Play />Review my code</Button>
            {busy && <Spinner label="Reviewing (can take up to a minute)" />}
          </div>
        </form>
      </SectionCard>

      {opening && <LoadingBlock lines={3} label="Opening review" />}
      {current && !opening && (
        <SectionCard title="Review" description={`${titleCase(current.review.language || "unknown language")} · ${formatDate(current.review.created_at)}`}>
          <Review review={current.review} code={current.code} line={line} onLine={setLine} />
        </SectionCard>
      )}

      <SectionCard title="Past reviews">
        {history.loading && !history.data ? <LoadingBlock lines={2} label="Loading reviews" /> : history.error ? <ErrorState error={history.error} onRetry={history.reload} />
          : (history.data?.items.length ?? 0) === 0 ? <EmptyState title="No reviews yet" hint="Reviews you request appear here." />
          : <ul className="divide-y">{history.data!.items.map((h) => (
            <li key={h.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
              <div className="min-w-0">
                <p className="truncate">{h.summary || "Review"}</p>
                <p className="text-xs text-muted-foreground">{titleCase(h.language || "unknown")} · {formatDate(h.created_at)}{h.overall != null ? ` · overall ${h.overall} / 5` : ""} · {h.executed ? "run in sandbox" : "not run"}</p>
              </div>
              <Button type="button" variant="outline" size="sm" onClick={() => void open(h.id)}>Open</Button>
            </li>
          ))}</ul>}
        <Notes notes={["Past reviews keep the feedback but not your code."]} />
      </SectionCard>
    </div>
  );
}
