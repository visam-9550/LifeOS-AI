"use client";

import { useState } from "react";
import { BarChart3, Table2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { niceCeiling, type Point } from "@/lib/email-drafts-insights";

/** Ranked horizontal bars for counts (largest first, one hue). Names and figures are text; the bar is only a reinforcement. */
export function CountBars({ rows, caption, unit = "messages" }: { rows: { label: string; value: number; detail?: string }[]; caption: string; unit?: string }) {
  const largest = Math.max(...rows.map((r) => r.value), 0);
  return (
    <ol className="space-y-3" aria-label={caption}>
      {rows.map((r) => (
        <li key={r.label} className="grid gap-1" title={`${r.label}: ${r.value} ${unit}`}>
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span className="truncate font-medium">{r.label}</span>
            <span className="shrink-0 tabular-nums text-muted-foreground">{r.value}</span>
          </div>
          <div className="h-2 w-full rounded-r-[4px] bg-[var(--viz-track)]" aria-hidden>
            <div className="h-2 rounded-r-[4px] bg-[var(--viz-single)]" style={{ width: `${largest ? (r.value / largest) * 100 : 0}%` }} />
          </div>
          {r.detail && <p className="truncate text-xs text-muted-foreground">{r.detail}</p>}
        </li>
      ))}
    </ol>
  );
}

const W = 640;
const H = 220;
const M = { left: 36, right: 8, top: 10, bottom: 28 };
const PW = W - M.left - M.right;
const PH = H - M.top - M.bottom;
const TICKS = 4;

/** Thin single-hue columns on one baseline with a hairline grid. Hover or focus a column for its exact value; a table view carries the same data. */
export function Columns({ points, caption, unit = "messages", firstHeader }: { points: Point[]; caption: string; unit?: string; firstHeader: string }) {
  const [active, setActive] = useState<number | null>(null);
  const [asTable, setAsTable] = useState(false);
  const ceiling = niceCeiling(Math.max(0, ...points.map((p) => p.value)));
  const slot = PW / Math.max(points.length, 1);
  const barW = Math.min(18, Math.max(2, slot - 3));
  const y = (v: number) => M.top + PH - (v / ceiling) * PH;
  const every = Math.ceil(points.length / 8);

  return (
    <figure className="space-y-2">
      <figcaption className="flex items-center justify-between gap-2">
        <span className="text-sm font-medium">{caption}</span>
        <Button type="button" variant="ghost" size="sm" aria-pressed={asTable} onClick={() => setAsTable((v) => !v)}>
          {asTable ? <BarChart3 /> : <Table2 />}{asTable ? "View as chart" : "View as table"}
        </Button>
      </figcaption>
      {asTable ? (
        <div className="max-h-72 overflow-auto rounded-lg border">
          <table className="w-full text-sm">
            <caption className="sr-only">{caption}</caption>
            <thead className="bg-muted/50 text-left text-xs text-muted-foreground"><tr><th scope="col" className="px-3 py-2">{firstHeader}</th><th scope="col" className="px-3 py-2 text-right">{unit}</th></tr></thead>
            <tbody className="divide-y tabular-nums">
              {points.map((p) => <tr key={p.key}><th scope="row" className="px-3 py-1.5 text-left font-normal">{p.key}</th><td className="px-3 py-1.5 text-right">{p.value}</td></tr>)}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="relative">
          <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="group" aria-label={caption}>
            {Array.from({ length: TICKS + 1 }, (_, i) => {
              const v = (ceiling / TICKS) * i;
              return (
                <g key={i}>
                  <line x1={M.left} x2={W - M.right} y1={y(v)} y2={y(v)} stroke={i === 0 ? "var(--viz-axis)" : "var(--viz-grid)"} strokeWidth={1} />
                  <text x={M.left - 6} y={y(v) + 4} textAnchor="end" fontSize={11} fill="var(--viz-muted)">{Number.isInteger(v) ? v : v.toFixed(1)}</text>
                </g>
              );
            })}
            {points.map((p, i) => {
              const cx = M.left + slot * i + slot / 2;
              const h = M.top + PH - y(p.value);
              return (
                <g key={p.key} tabIndex={0} role="img" aria-label={`${p.key}: ${p.value} ${unit}`} className="outline-none"
                   onMouseEnter={() => setActive(i)} onMouseLeave={() => setActive(null)} onFocus={() => setActive(i)} onBlur={() => setActive(null)}>
                  <rect x={cx - slot / 2} y={M.top} width={slot} height={PH} fill="transparent" />
                  {active === i && <rect x={cx - slot / 2} y={M.top} width={slot} height={PH} fill="var(--viz-grid)" opacity={0.45} />}
                  {p.value > 0 && <rect x={cx - barW / 2} y={y(p.value)} width={barW} height={h} rx={Math.min(3, barW / 2)} fill="var(--viz-single)" />}
                  {i % every === 0 && <text x={cx} y={H - 10} textAnchor="middle" fontSize={11} fill="var(--viz-muted)">{p.label}</text>}
                </g>
              );
            })}
          </svg>
          {active !== null && points[active] && (
            <div role="status" className="pointer-events-none absolute top-1 z-10 -translate-x-1/2 rounded-lg border bg-popover px-3 py-2 text-xs shadow-md"
                 style={{ left: `${Math.min(85, Math.max(15, ((M.left + slot * active + slot / 2) / W) * 100))}%` }}>
              <p className="font-medium">{points[active].key}</p>
              <p className="tabular-nums">{points[active].value} {unit}</p>
            </div>
          )}
        </div>
      )}
    </figure>
  );
}
