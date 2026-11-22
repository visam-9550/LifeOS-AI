"use client";

import { useState } from "react";
import { Flag, Lock, Play } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { SelectField } from "@/components/finance/fields";
import { EmptyState, ErrorState, errorMessage, LoadingBlock, SectionCard, Spinner } from "@/components/finance/ui-states";
import { EvaluationView, PRACTICE_NOTE, SummaryView } from "@/components/learning/interviews-eval";
import { formatDate } from "@/components/learning/mentor-shared";
import { useAsync } from "@/hooks/use-async";
import { titleCase } from "@/lib/learning-mentor-text";
import { answerInterview, finishInterview, getInterview, listInterviews, listRoles, startInterview } from "@/services/learning-mentor";
import type { AnswerEvaluation, Interview, InterviewAnswer, InterviewKind, Level } from "@/types/learning-mentor";

const LEVELS = [{ value: "beginner", label: "Beginner" }, { value: "intermediate", label: "Intermediate" }, { value: "advanced", label: "Advanced" }];
const KINDS = [{ value: "technical", label: "Technical" }, { value: "behavioral", label: "Behavioral" }, { value: "coding", label: "Coding" }];
const MAX_ANSWER = 6000;

function Session({ initial, onChanged }: { initial: Interview; onChanged: () => void }) {
  const [iv, setIv] = useState<Interview>(initial);
  const [qid, setQid] = useState<string>(() => (initial.questions.find((q) => !initial.answers.some((a) => a.question_id === q.id)) ?? initial.questions[0])?.id ?? "");
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [finishing, setFinishing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [evals, setEvals] = useState<Record<string, AnswerEvaluation>>({});

  const done = iv.status === "completed";
  const question = iv.questions.find((q) => q.id === qid);
  const stored: InterviewAnswer | undefined = iv.answers.find((a) => a.question_id === qid);
  const live = evals[qid];
  const locked = !!stored || done;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!question || !draft.trim() || busy || locked) return;
    setBusy(true);
    setError(null);
    try {
      const ev = await answerInterview(iv.id, question.id, draft);
      setEvals((m) => ({ ...m, [question.id]: ev }));
      setIv((cur) => ({
        ...cur,
        answers: [...cur.answers, { question_id: question.id, answer: draft, dimensions: ev.dimensions, overall_percent: ev.overall_percent, strengths: ev.strengths, improvements: ev.improvements }],
        questions: ev.follow_up && !cur.questions.some((q) => q.id === ev.follow_up!.id)
          ? [...cur.questions, { id: ev.follow_up.id, text: ev.follow_up.text, topic: question.topic, follow_up_of: question.id }] : cur.questions,
      }));
      setDraft("");
      toast.success(ev.follow_up ? "Answer evaluated. A follow-up question was added." : "Answer evaluated.");
      onChanged();
    } catch (err) {
      setError(errorMessage(err));
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function finish() {
    setFinishing(true);
    setError(null);
    try {
      setIv(await finishInterview(iv.id));
      toast.success("Interview finished.");
      onChanged();
    } catch (err) {
      setError(errorMessage(err));
      toast.error(errorMessage(err));
    } finally {
      setFinishing(false);
    }
  }

  return (
    <SectionCard title={`${iv.role} · ${titleCase(iv.kind)} · ${iv.level}`} description={done ? "Finished" : "Answer one question at a time. Answered questions are locked."}
                 actions={!done && <Button type="button" variant="outline" size="sm" disabled={iv.answers.length === 0 || finishing} onClick={() => void finish()}><Flag />Finish interview</Button>}>
      {finishing && <Spinner label="Finishing" />}
      <div className="grid gap-4 md:grid-cols-[14rem_1fr]">
        <nav aria-label="Questions"><ol className="space-y-1.5">{iv.questions.map((q, i) => {
          const answered = iv.answers.some((a) => a.question_id === q.id);
          return (
            <li key={q.id}>
              <button type="button" onClick={() => { setQid(q.id); setError(null); }} aria-current={q.id === qid} className="flex w-full items-center justify-between gap-2 rounded-lg border p-2 text-left text-xs hover:bg-accent aria-[current=true]:border-primary">
                <span>{q.follow_up_of ? "Follow-up" : `Question ${i + 1}`}</span>
                <span className="inline-flex items-center gap-1 text-muted-foreground">{answered ? <><Lock className="size-3" aria-hidden />Answered</> : "Open"}</span>
              </button>
            </li>
          );
        })}</ol></nav>

        <div className="space-y-4">
          {question ? (
            <>
              <div className="space-y-1">
                <p className="text-xs text-muted-foreground">{titleCase(question.topic)}{question.follow_up_of ? " · follow-up" : ""}</p>
                <p className="font-medium">{question.text}</p>
              </div>
              <form onSubmit={(e) => void submit(e)} className="space-y-2">
                <Label htmlFor="iv-answer">Your answer</Label>
                <Textarea id="iv-answer" rows={7} maxLength={MAX_ANSWER} disabled={locked || busy} value={locked ? (stored?.answer ?? "") : draft} readOnly={locked}
                          onChange={(e) => setDraft(e.target.value)} className="rounded-lg border p-3" placeholder={locked ? "" : "Write your answer as you would say it."} />
                {locked && <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><Lock className="size-3.5" aria-hidden />{stored ? "This question is answered and locked." : "This interview is finished."}</p>}
                {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
                {!locked && <div className="flex items-center gap-3"><Button type="submit" disabled={busy || !draft.trim()}>Submit answer</Button>{busy && <Spinner label="Evaluating (can take up to a minute)" />}</div>}
              </form>
              {stored && stored.dimensions.length > 0 && (
                <EvaluationView dimensions={stored.dimensions} overall={stored.overall_percent} strengths={stored.strengths} improvements={stored.improvements} note={live?.note} />
              )}
              {done && question.strong_answer_covers && question.strong_answer_covers.length > 0 && (
                <section className="space-y-1.5" aria-label="A strong answer covers">
                  <h3 className="text-sm font-semibold">A strong answer covers</h3>
                  <ul className="list-disc space-y-1 pl-5 text-sm">{question.strong_answer_covers.map((t, i) => <li key={i}>{t}</li>)}</ul>
                </section>
              )}
            </>
          ) : <EmptyState title="No questions" />}
        </div>
      </div>
      {!done && error && !question && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {done && iv.summary && <div className="border-t pt-4"><SummaryView summary={iv.summary} /></div>}
      {!done && <p className="text-xs text-muted-foreground">{PRACTICE_NOTE}</p>}
    </SectionCard>
  );
}

export function InterviewsTab() {
  const roles = useAsync((s) => listRoles(s), []);
  const history = useAsync((s) => listInterviews(s), []);
  const [role, setRole] = useState("");
  const [level, setLevel] = useState<Level>("intermediate");
  const [kind, setKind] = useState<InterviewKind>("technical");
  const [count, setCount] = useState("5");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [active, setActive] = useState<Interview | null>(null);
  const [opening, setOpening] = useState(false);

  const roleList = roles.data ?? [];
  const chosen = role || roleList[0]?.name || "";

  async function start(e: React.FormEvent) {
    e.preventDefault();
    const n = Number(count);
    if (!chosen || busy) return;
    if (!Number.isInteger(n) || n < 3 || n > 10) return setError("Choose between 3 and 10 questions.");
    setBusy(true);
    setError(null);
    try {
      setActive(await startInterview({ role: chosen, level, kind, count: n }));
      toast.success("Interview ready.");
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
      setActive(await getInterview(id));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setOpening(false);
    }
  }

  return (
    <div className="space-y-6">
      <SectionCard title="Mock interview" description="Practice questions generated by AI for a role. Your answers are scored on six dimensions with evidence quoted from what you wrote.">
        {roles.error ? <ErrorState error={roles.error} onRetry={roles.reload} /> : (
          <form onSubmit={(e) => void start(e)} className="flex flex-wrap items-end gap-3">
            <div className="min-w-48"><SelectField id="iv-role" label="Role" value={chosen} onChange={(e) => setRole(e.target.value)} options={roleList.map((r) => ({ value: r.name, label: r.name }))} /></div>
            <div className="w-40"><SelectField id="iv-level" label="Level" options={LEVELS} value={level} onChange={(e) => setLevel(e.target.value as Level)} /></div>
            <div className="w-40"><SelectField id="iv-kind" label="Kind" options={KINDS} value={kind} onChange={(e) => setKind(e.target.value as InterviewKind)} /></div>
            <div className="w-28"><SelectField id="iv-count" label="Questions" value={count} onChange={(e) => setCount(e.target.value)} options={Array.from({ length: 8 }, (_, i) => ({ value: String(i + 3), label: String(i + 3) }))} /></div>
            <Button type="submit" disabled={busy || !chosen}><Play />Start interview</Button>
            {busy && <Spinner label="Preparing questions (can take up to a minute)" />}
          </form>
        )}
        {error && !active && <p role="alert" className="text-sm text-destructive">{error}</p>}
        <p className="text-xs text-muted-foreground">{PRACTICE_NOTE}</p>
      </SectionCard>

      {opening && <LoadingBlock label="Opening interview" />}
      {active && !opening && <Session key={active.id} initial={active} onChanged={history.reload} />}

      <SectionCard title="Past interviews">
        {history.loading && !history.data ? <LoadingBlock lines={2} label="Loading interviews" /> : history.error ? <ErrorState error={history.error} onRetry={history.reload} />
          : (history.data?.items.length ?? 0) === 0 ? <EmptyState title="No interviews yet" hint="Start one above." />
          : <ul className="divide-y">{history.data!.items.map((h) => (
            <li key={h.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
              <div><p className="font-medium">{h.role} · {titleCase(h.kind)} · {h.level}</p>
                <p className="text-xs text-muted-foreground">{formatDate(h.created_at)} · {h.answered} answered · {h.status === "completed" ? `finished${h.overall_percent != null ? `, overall ${h.overall_percent}%` : ""}` : "in progress"}</p></div>
              <Button type="button" variant="outline" size="sm" onClick={() => void open(h.id)}>{h.status === "completed" ? "Review" : "Resume"}</Button>
            </li>
          ))}</ul>}
      </SectionCard>
    </div>
  );
}
