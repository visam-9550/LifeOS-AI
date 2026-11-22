"use client";

import { useState } from "react";
import { BarChart3, Table2 } from "lucide-react";
import { Button } from "@/components/ui/button";

/**
 * Skills split into verified (backed by assessments) and self-reported only: one stacked bar, two series, a legend with counts and
 * a table view. The two are labelled separately everywhere; they are never summed into one "known" figure.
 */
export function SkillSplit({ verified, selfReported }: { verified: number; selfReported: number }) {
  const [asTable, setAsTable] = useState(false);
  const total = verified + selfReported;
  const v = total ? (verified / total) * 100 : 0;
  return (
    <figure className="space-y-3">
      <figcaption className="flex flex-wrap items-center justify-between gap-2">
        <ul className="flex items-center gap-4 text-xs text-muted-foreground" aria-label="Legend">
          <li className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-[var(--viz-single)]" aria-hidden />Verified by assessments: {verified}</li>
          <li className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-[var(--viz-muted)]" aria-hidden />Self-reported only: {selfReported}</li>
        </ul>
        <Button type="button" variant="ghost" size="sm" onClick={() => setAsTable((x) => !x)} aria-pressed={asTable}>
          {asTable ? <BarChart3 /> : <Table2 />}{asTable ? "View as chart" : "View as table"}
        </Button>
      </figcaption>
      {asTable ? (
        <table className="w-full text-sm">
          <caption className="sr-only">Skills by evidence</caption>
          <thead className="text-left text-xs text-muted-foreground"><tr><th scope="col" className="py-1">Kind</th><th scope="col" className="py-1 text-right">Skills</th></tr></thead>
          <tbody className="tabular-nums">
            <tr><th scope="row" className="py-1 text-left font-medium">Verified</th><td className="py-1 text-right">{verified}</td></tr>
            <tr><th scope="row" className="py-1 text-left font-medium">Self-reported only</th><td className="py-1 text-right">{selfReported}</td></tr>
          </tbody>
        </table>
      ) : (
        <div role="img" aria-label={`${verified} verified skills and ${selfReported} self-reported only`} title={`${verified} verified, ${selfReported} self-reported only`}
             className="flex h-3 w-full gap-0.5 overflow-hidden rounded-[6px] bg-[var(--viz-track)]">
          {verified > 0 && <div className="h-full bg-[var(--viz-single)]" style={{ width: `${v}%` }} />}
          {selfReported > 0 && <div className="h-full bg-[var(--viz-muted)]" style={{ width: `${100 - v}%` }} />}
        </div>
      )}
    </figure>
  );
}
