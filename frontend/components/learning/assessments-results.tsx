"use client";

import { CheckCircle2, CircleHelp, XCircle } from "lucide-react";
import { Meter } from "@/components/finance/charts/meter";
import { Notes, SectionCard } from "@/components/finance/ui-states";
import { GapBars } from "@/components/learning/overview-gap-bars";
import { Badge } from "@/components/ui/badge";
import { dateTimeLabel, levelLabel, methodLabel, scorePercent } from "@/lib/learning-format";
import type { AssessmentResults, ResultItem } from "@/types/learning";

export function AssessmentResultsView({ r }: { r: AssessmentResults }) {
  const p = r.proficiency;
  return (
    <div className="space-y-6">
      <SectionCard title={`Results: ${r.skill}`} description={`Submitted ${dateTimeLabel(r.submitted_at)}`}>
        <Meter label="Score" percent={r.score_percent} figure={`${r.answered} answered · ${r.skipped} skipped`} />
        <Notes notes={[r.note]} />
      </SectionCard>

      <SectionCard title="Proficiency evidence" description="A verified level appears only when enough evidence supports it.">
        <div className="space-y-3 text-sm">
          <p className="flex flex-wrap items-center gap-2">
            {p.verified_level ? <Badge variant="accent">Verified level: {levelLabel(p.verified_level)}</Badge> : <Badge variant="outline">No verified level yet</Badge>}
            <span className="text-muted-foreground">Confidence: {p.confidence}</span>
          </p>
          <p>{p.message}</p>
          <p className="text-muted-foreground">{p.reason}</p>
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <div><dt className="text-xs text-muted-foreground">Pieces of evidence</dt><dd className="font-semibold tabular-nums">{p.evidence_count}</dd></div>
            <div><dt className="text-xs text-muted-foreground">Assessments counted</dt><dd className="font-semibold tabular-nums">{p.assessments}</dd></div>
            {p.previous_level && <div><dt className="text-xs text-muted-foreground">Previously verified</dt><dd className="font-semibold">{levelLabel(p.previous_level)}</dd></div>}
          </dl>
          {Object.keys(p.band_scores).length > 0 && (
            <table className="w-full max-w-sm text-sm">
              <caption className="mb-1 text-left text-xs text-muted-foreground">Score by difficulty band</caption>
              <thead className="text-left text-xs text-muted-foreground"><tr><th scope="col" className="py-1">Band</th><th scope="col" className="py-1 text-right">Score</th></tr></thead>
              <tbody className="tabular-nums">
                {Object.entries(p.band_scores).map(([band, v]) => <tr key={band}><th scope="row" className="py-1 text-left font-medium">{levelLabel(band)}</th><td className="py-1 text-right">{v === null ? "No evidence" : `${scorePercent(v)}%`}</td></tr>)}
              </tbody>
            </table>
          )}
        </div>
      </SectionCard>

      <SectionCard title="Knowledge gaps" description="Topics where this assessment shows weaker results.">
        {r.gaps.length === 0 ? <p className="text-sm text-muted-foreground">No gaps were recorded from this assessment.</p> : <GapBars gaps={r.gaps.map((g) => ({ skill: r.skill, topic: g.topic, score: g.score, evidence: g.evidence }))} />}
      </SectionCard>

      <SectionCard title="Question by question">
        <ol className="space-y-3">{r.results.map((x, i) => <ResultCard key={x.question_id} n={i + 1} x={x} />)}</ol>
      </SectionCard>
    </div>
  );
}

function ResultCard({ n, x }: { n: number; x: ResultItem }) {
  const pct = scorePercent(x.score);
  const verdict = pct >= 100 ? { Icon: CheckCircle2, text: "Correct", color: "var(--viz-good)" } : pct > 0 ? { Icon: CircleHelp, text: "Partly correct", color: "var(--viz-warning)" } : { Icon: XCircle, text: "Incorrect", color: "var(--viz-critical)" };
  const code = x.type === "coding";
  return (
    <li className="space-y-2 rounded-xl border p-4 text-sm bg-card shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-medium">{n}. {x.question}</p>
        <span className="flex items-center gap-1.5 font-medium"><verdict.Icon className="size-4" style={{ color: verdict.color }} aria-hidden />{verdict.text} ({pct}%)</span>
      </div>
      <p className="flex flex-wrap gap-1.5"><Badge variant="outline">{x.type}</Badge><Badge variant="outline">{x.topic}</Badge><Badge variant="secondary">{methodLabel(x.method)}</Badge></p>
      <div><p className="text-xs text-muted-foreground">Your answer</p>{x.your_answer ? <p className={code ? "whitespace-pre-wrap rounded bg-muted p-2 font-mono text-xs" : "whitespace-pre-wrap"}>{x.your_answer}</p> : <p className="text-muted-foreground">Skipped</p>}</div>
      {x.correct_answer && <p><span className="text-muted-foreground">Correct answer: </span><strong>{x.correct_answer}</strong></p>}
      {x.explanation && <p className="text-muted-foreground">{x.explanation}</p>}
      {x.missed_criteria.length > 0 && (
        <div><p className="text-xs font-medium">Missed rubric criteria</p><ul className="list-disc pl-5 text-muted-foreground">{x.missed_criteria.map((c) => <li key={c}>{c}</li>)}</ul></div>
      )}
      {!x.executed && (x.type === "coding" || x.type === "practical") && <p className="text-xs text-muted-foreground">Your code was read, not run.</p>}
    </li>
  );
}
