"use client";

import { Quote, ScoreBars } from "@/components/learning/mentor-shared";
import { QuoteBadge } from "@/components/learning/mentor-shared";
import { titleCase } from "@/lib/learning-mentor-text";
import type { EvalPoint, InterviewDimension, InterviewSummary } from "@/types/learning-mentor";

export const PRACTICE_NOTE = "This is practice feedback computed from what you wrote. It is not an employer's assessment and predicts nothing about hiring.";

function Points({ title, items }: { title: string; items: EvalPoint[] }) {
  if (!items.length) return null;
  return (
    <section className="space-y-1.5" aria-label={title}>
      <h4 className="text-sm font-semibold">{title}</h4>
      <ul className="space-y-2 text-sm">{items.map((p, i) => <li key={i}><p>{p.point}</p>{p.quote && <Quote text={p.quote} verified />}</li>)}</ul>
    </section>
  );
}

export function EvaluationView({ dimensions, overall, strengths, improvements, note }: {
  dimensions: InterviewDimension[]; overall: number; strengths: EvalPoint[]; improvements: EvalPoint[]; note?: string;
}) {
  const quoted = dimensions.filter((d) => d.evidence_quote);
  return (
    <div className="space-y-4 rounded-lg border bg-muted/20 p-4" aria-label="Evaluation">
      <p className="text-sm"><span className="font-medium">Overall for this answer:</span> <span className="text-lg font-semibold tabular-nums">{overall}%</span></p>
      <ScoreBars caption="Dimension scores out of 5" rows={dimensions.map((d) => ({ label: d.dimension, score: d.score, reason: d.reason }))} />
      {quoted.length > 0 && (
        <section className="space-y-1.5" aria-label="Evidence from your answer">
          <h4 className="text-sm font-semibold">Evidence from your answer</h4>
          <ul className="space-y-2 text-xs">{quoted.map((d) => (
            <li key={d.dimension} className="space-y-0.5"><span className="font-medium">{titleCase(d.dimension)}</span>
              <blockquote className="border-l-2 pl-3 italic text-muted-foreground">“{d.evidence_quote}”</blockquote><QuoteBadge verified={d.quote_verified} /></li>
          ))}</ul>
        </section>
      )}
      <Points title="Strengths" items={strengths} />
      <Points title="Improvements" items={improvements} />
      <p role="note" className="text-xs text-muted-foreground">{note ?? PRACTICE_NOTE}</p>
    </div>
  );
}

export function SummaryView({ summary, weakestLabel }: { summary: InterviewSummary; weakestLabel?: string }) {
  const rows = Object.entries(summary.dimension_averages).map(([label, score]) => ({ label, score, reason: "" }));
  return (
    <div className="space-y-4" aria-label="Interview summary">
      <p className="text-sm"><span className="font-medium">Overall:</span> <span className="text-2xl font-semibold tabular-nums">{summary.overall_percent}%</span></p>
      <p className="text-sm text-muted-foreground">{summary.answered} of {summary.questions} questions answered{summary.unanswered > 0 ? ` (${summary.unanswered} unanswered)` : ""}.</p>
      <ScoreBars caption="Average score per dimension out of 5" rows={rows} />
      {summary.weakest_dimension && <p className="text-sm">Weakest dimension: <span className="font-medium">{weakestLabel ?? titleCase(summary.weakest_dimension)}</span></p>}
      <p role="note" className="text-xs text-muted-foreground">{summary.note || PRACTICE_NOTE}</p>
    </div>
  );
}
