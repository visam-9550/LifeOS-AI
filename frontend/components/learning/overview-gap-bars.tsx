"use client";

import { useState } from "react";
import { BarChart3, Table2, TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { gapPercent, isWeakSignal, rankGaps } from "@/lib/learning-format";
import type { KnowledgeGap } from "@/types/learning";

/**
 * Knowledge gaps as ranked horizontal bars (weakest first, one hue). The bar is the server's 0-1 score; a gap backed by fewer than
 * two pieces of evidence carries a text + icon "weak signal" label. Hover or focus a row for the exact figures; a table view carries
 * the same data. `action` renders an optional per-gap button (e.g. "Assess this skill").
 */
export function GapBars({ gaps, action }: { gaps: KnowledgeGap[]; action?: (gap: KnowledgeGap) => React.ReactNode }) {
  const [asTable, setAsTable] = useState(false);
  const rows = rankGaps(gaps);
  return (
    <figure className="space-y-3">
      <figcaption className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-muted-foreground">Mastery score per topic from your assessments (0-100%, lowest first).</p>
        <Button type="button" variant="ghost" size="sm" onClick={() => setAsTable((v) => !v)} aria-pressed={asTable}>
          {asTable ? <BarChart3 /> : <Table2 />}{asTable ? "View as chart" : "View as table"}
        </Button>
      </figcaption>
      {asTable ? (
        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full text-sm">
            <caption className="sr-only">Knowledge gaps: score and evidence per topic</caption>
            <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
              <tr><th scope="col" className="px-3 py-2">Skill</th><th scope="col" className="px-3 py-2">Topic</th><th scope="col" className="px-3 py-2 text-right">Score</th><th scope="col" className="px-3 py-2 text-right">Evidence</th><th scope="col" className="px-3 py-2">Signal</th>{action && <th scope="col" className="px-3 py-2"><span className="sr-only">Action</span></th>}</tr>
            </thead>
            <tbody className="divide-y tabular-nums">
              {rows.map((g) => (
                <tr key={`${g.skill}/${g.topic}`}>
                  <th scope="row" className="px-3 py-2 text-left font-medium">{g.skill}</th>
                  <td className="px-3 py-2">{g.topic}</td>
                  <td className="px-3 py-2 text-right">{gapPercent(g.score)}%</td>
                  <td className="px-3 py-2 text-right">{g.evidence}</td>
                  <td className="px-3 py-2">{isWeakSignal(g) ? "Weak signal" : "Enough evidence"}</td>
                  {action && <td className="px-3 py-2 text-right">{action(g)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <ol className="space-y-3" aria-label="Knowledge gaps, lowest score first">
          {rows.map((g) => {
            const pct = gapPercent(g.score);
            const weak = isWeakSignal(g);
            return (
              <li key={`${g.skill}/${g.topic}`} tabIndex={0} title={`${g.skill} / ${g.topic}: ${pct}% from ${g.evidence} piece${g.evidence === 1 ? "" : "s"} of evidence`}
                  className="grid gap-1 rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring">
                <div className="flex items-baseline justify-between gap-3 text-sm">
                  <span className="truncate font-medium">{g.topic} <span className="font-normal text-muted-foreground">({g.skill})</span></span>
                  <span className="shrink-0 tabular-nums text-muted-foreground">{pct}%</span>
                </div>
                <div className="h-2 w-full rounded-r-[4px] bg-[var(--viz-track)]" aria-hidden>
                  <div className="h-2 rounded-r-[4px] bg-[var(--viz-single)]" style={{ width: `${pct}%` }} />
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                  <span className="flex items-center gap-1.5">
                    {g.evidence} evidence
                    {weak && <span className="flex items-center gap-1 font-medium text-foreground"><TriangleAlert className="size-3.5" style={{ color: "var(--viz-warning)" }} aria-hidden />Weak signal</span>}
                  </span>
                  {action?.(g)}
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </figure>
  );
}
