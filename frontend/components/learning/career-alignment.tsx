"use client";

import { useState } from "react";
import { ArrowDownCircle, CheckCircle2, CircleX, UserCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { EmptyState, SectionCard } from "@/components/finance/ui-states";
import { formatDate } from "@/components/learning/mentor-shared";
import type { Alignment, AlignmentSnapshot, RequirementStatus } from "@/types/learning-mentor";

const STATUS: Record<RequirementStatus, { Icon: typeof CheckCircle2; label: string; color: string }> = {
  verified_meets: { Icon: CheckCircle2, label: "Verified: meets", color: "var(--viz-good)" },
  self_reported_meets: { Icon: UserCheck, label: "Self-reported: meets (not verified)", color: "var(--viz-warning)" },
  below_verified: { Icon: ArrowDownCircle, label: "Below target (verified level)", color: "var(--viz-warning)" },
  below_self_reported: { Icon: ArrowDownCircle, label: "Below target (self-reported level)", color: "var(--viz-warning)" },
  missing: { Icon: CircleX, label: "Missing", color: "var(--viz-critical)" },
};

export function StatusLabel({ status }: { status: RequirementStatus }) {
  const s = STATUS[status] ?? STATUS.missing;
  return <span className="inline-flex items-center gap-1.5 text-xs font-medium"><s.Icon className="size-3.5 shrink-0" style={{ color: s.color }} aria-hidden />{s.label}</span>;
}

export function AlignmentCard({ data }: { data: Alignment }) {
  const verified = Math.max(0, Math.min(data.verified_percent, 100));
  const total = Math.max(verified, Math.min(data.alignment_percent, 100));
  return (
    <SectionCard title={`Estimated alignment: ${data.role}`} description={`Computed ${formatDate(data.computed_at)} from your recorded skills.`}>
      <div className="flex flex-wrap items-end gap-x-8 gap-y-3">
        <div>
          <p className="text-4xl font-semibold tabular-nums">{data.alignment_percent}%</p>
          <p className="text-xs text-muted-foreground">estimated alignment · {data.met} of {data.total} requirements met</p>
        </div>
        <div>
          <p className="text-2xl font-semibold tabular-nums">{data.verified_percent}%</p>
          <p className="text-xs text-muted-foreground">verified by assessments</p>
        </div>
        {data.changed_since_last != null && <p className="text-xs text-muted-foreground">{data.changed_since_last > 0 ? "+" : ""}{data.changed_since_last} points since the previous check</p>}
      </div>
      <div role="img" aria-label={`Verified ${data.verified_percent} percent of ${data.alignment_percent} percent estimated`} className="h-2.5 w-full overflow-hidden rounded-[5px] bg-[var(--viz-track)]">
        <div className="flex h-full" style={{ width: `${total}%` }}>
          <div className="h-full bg-[var(--viz-income)]" style={{ width: total ? `${(verified / total) * 100}%` : 0 }} />
          <div className="h-full flex-1 rounded-r-[5px] bg-[var(--viz-expense)]" />
        </div>
      </div>
      <ul className="flex flex-wrap gap-4 text-xs text-muted-foreground" aria-label="Legend">
        <li className="flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-sm bg-[var(--viz-income)]" />Verified by assessments</li>
        <li className="flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-sm bg-[var(--viz-expense)]" />Self-reported (counts at half credit)</li>
      </ul>
      <p role="note" className="rounded-lg bg-muted/50 p-3 text-xs text-muted-foreground">{data.disclaimer}</p>

      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <caption className="sr-only">Requirements for {data.role}</caption>
          <thead><tr className="text-left text-xs text-muted-foreground">
            <th scope="col" className="py-1 pr-3 font-medium">Requirement</th><th scope="col" className="py-1 pr-3 font-medium">Needed</th>
            <th scope="col" className="py-1 pr-3 font-medium">Your level</th><th scope="col" className="py-1 font-medium">Status</th>
          </tr></thead>
          <tbody>{data.requirements.map((r) => (
            <tr key={r.requirement} className="border-t align-top">
              <th scope="row" className="py-1.5 pr-3 text-left font-medium">{r.requirement}</th>
              <td className="py-1.5 pr-3 capitalize">{r.needed_level}</td>
              <td className="py-1.5 pr-3 capitalize">{r.your_level ?? "none recorded"}</td>
              <td className="py-1.5"><StatusLabel status={r.status} /></td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </SectionCard>
  );
}

const W = 480;
const H = 160;
const PAD = { l: 34, r: 12, t: 10, b: 22 };

/** Estimated vs verified alignment over time: two lines on a 0-100 scale, hairline grid, hover/focus tooltips, and a table view. */
export function HistoryChart({ history }: { history: AlignmentSnapshot[] }) {
  const [table, setTable] = useState(false);
  const [active, setActive] = useState<number | null>(null);
  if (history.length === 0) return <EmptyState title="No history yet" hint="A snapshot is saved each time you view your alignment for a role." />;
  const x = (i: number) => PAD.l + (history.length === 1 ? (W - PAD.l - PAD.r) / 2 : (i / (history.length - 1)) * (W - PAD.l - PAD.r));
  const y = (v: number) => PAD.t + (1 - v / 100) * (H - PAD.t - PAD.b);
  const path = (key: "alignment_percent" | "verified_percent") => history.map((h, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(h[key]).toFixed(1)}`).join(" ");
  const ink = "var(--foreground)";
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <ul className="flex flex-wrap gap-4 text-xs text-muted-foreground" aria-label="Legend">
          <li className="flex items-center gap-1.5"><span aria-hidden className="h-0.5 w-4 bg-[var(--viz-income)]" />Estimated alignment</li>
          <li className="flex items-center gap-1.5"><span aria-hidden className="h-0.5 w-4 bg-[var(--viz-expense)]" />Verified by assessments</li>
        </ul>
        <Button type="button" variant="ghost" size="sm" aria-pressed={table} onClick={() => setTable((t) => !t)}>{table ? "Show chart" : "Show table"}</Button>
      </div>
      {table ? (
        <table className="w-full text-sm">
          <caption className="sr-only">Alignment history</caption>
          <thead><tr className="text-left text-xs text-muted-foreground"><th scope="col" className="py-1 pr-3 font-medium">Date</th><th scope="col" className="py-1 pr-3 font-medium">Estimated</th><th scope="col" className="py-1 font-medium">Verified</th></tr></thead>
          <tbody>{history.map((h, i) => <tr key={i} className="border-t"><th scope="row" className="py-1 pr-3 text-left font-normal">{formatDate(h.at)}</th><td className="py-1 pr-3 tabular-nums">{h.alignment_percent}%</td><td className="py-1 tabular-nums">{h.verified_percent}%</td></tr>)}</tbody>
        </table>
      ) : (
        <div className="relative">
          <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Estimated and verified alignment over time" className="h-auto w-full">
            {[0, 50, 100].map((v) => (
              <g key={v}>
                <line x1={PAD.l} x2={W - PAD.r} y1={y(v)} y2={y(v)} stroke="var(--viz-grid)" strokeWidth={1} />
                <text x={PAD.l - 6} y={y(v) + 3} textAnchor="end" fontSize={10} fill={ink}>{v}%</text>
              </g>
            ))}
            <text x={PAD.l} y={H - 6} fontSize={10} fill={ink}>{formatDate(history[0].at)}</text>
            {history.length > 1 && <text x={W - PAD.r} y={H - 6} textAnchor="end" fontSize={10} fill={ink}>{formatDate(history[history.length - 1].at)}</text>}
            <path d={path("alignment_percent")} fill="none" stroke="var(--viz-income)" strokeWidth={2} strokeLinejoin="round" />
            <path d={path("verified_percent")} fill="none" stroke="var(--viz-expense)" strokeWidth={2} strokeLinejoin="round" />
            {history.map((h, i) => (
              <g key={i}>
                <circle cx={x(i)} cy={y(h.alignment_percent)} r={3.5} fill="var(--viz-income)" />
                <circle cx={x(i)} cy={y(h.verified_percent)} r={3.5} fill="var(--viz-expense)" />
                <rect x={x(i) - 10} y={PAD.t} width={20} height={H - PAD.t - PAD.b} fill="transparent" tabIndex={0}
                      aria-label={`${formatDate(h.at)}: estimated ${h.alignment_percent}%, verified ${h.verified_percent}%`}
                      onMouseEnter={() => setActive(i)} onMouseLeave={() => setActive(null)} onFocus={() => setActive(i)} onBlur={() => setActive(null)} />
              </g>
            ))}
          </svg>
          {active != null && (
            <p role="status" className="pointer-events-none absolute right-2 top-0 rounded-md border bg-popover px-2 py-1 text-xs shadow-sm">
              {formatDate(history[active].at)}: estimated {history[active].alignment_percent}%, verified {history[active].verified_percent}%
            </p>
          )}
        </div>
      )}
    </div>
  );
}
