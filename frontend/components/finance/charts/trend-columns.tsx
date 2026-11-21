"use client";

import { useState } from "react";
import { Table2, BarChart3 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { compactNumber, formatMoney, monthLabel, niceMax } from "@/lib/money";
import type { TrendPoint } from "@/types/finance";

const W = 640;
const H = 260;
const M = { left: 52, right: 12, top: 12, bottom: 38 };
const PLOT_W = W - M.left - M.right;
const PLOT_H = H - M.top - M.bottom;
const MAX_BAR = 14; // two bars per month, each well under the 24px cap
const GAP = 2; // surface gap between the two bars of a month
const TICKS = 4;

/** Column with a 4px rounded top and a square base (it grows from a single baseline). */
function columnPath(x: number, y: number, w: number, h: number): string {
  const r = Math.min(4, h / 2, w / 2);
  return `M${x},${y + h} L${x},${y + r} Q${x},${y} ${x + r},${y} L${x + w - r},${y} Q${x + w},${y} ${x + w},${y + r} L${x + w},${y + h} Z`;
}

interface Props {
  points: TrendPoint[];
  currency: string;
}

/**
 * Income (blue) and expenses (orange) per month. A month with no records is shown as "no records", never as a zero-height bar:
 * nothing recorded is different from nothing spent. Hover or focus a month for exact figures; a table view carries the same data.
 */
export function TrendColumns({ points, currency }: Props) {
  const [active, setActive] = useState<number | null>(null);
  const [asTable, setAsTable] = useState(false);
  const maxValue = niceMax(Math.max(0, ...points.flatMap((p) => [Number(p.income), Number(p.expense)])));
  const group = PLOT_W / Math.max(points.length, 1);
  const barWidth = Math.min(MAX_BAR, group / 2 - 4);
  const y = (v: number) => M.top + PLOT_H - (v / maxValue) * PLOT_H;

  return (
    <figure className="space-y-3">
      <figcaption className="flex flex-wrap items-center justify-between gap-2">
        <ul className="flex items-center gap-4 text-xs text-muted-foreground" aria-label="Legend">
          <li className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-[var(--viz-income)]" aria-hidden />Income</li>
          <li className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-[var(--viz-expense)]" aria-hidden />Expenses</li>
        </ul>
        <Button type="button" variant="ghost" size="sm" onClick={() => setAsTable((v) => !v)} aria-pressed={asTable}>
          {asTable ? <BarChart3 /> : <Table2 />}{asTable ? "View as chart" : "View as table"}
        </Button>
      </figcaption>

      {asTable ? (
        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full text-sm">
            <caption className="sr-only">Income and expenses by month in {currency}</caption>
            <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
              <tr><th className="px-3 py-2">Month</th><th className="px-3 py-2 text-right">Income</th><th className="px-3 py-2 text-right">Expenses</th><th className="px-3 py-2 text-right">Net</th><th className="px-3 py-2 text-right">Transactions</th></tr>
            </thead>
            <tbody className="divide-y tabular-nums">
              {points.map((p) => (
                <tr key={p.month}>
                  <th scope="row" className="px-3 py-2 text-left font-medium">{monthLabel(p.month, true)}{p.in_progress ? " (so far)" : ""}</th>
                  {p.transactions ? (
                    <>
                      <td className="px-3 py-2 text-right">{formatMoney(p.income, currency)}</td>
                      <td className="px-3 py-2 text-right">{formatMoney(p.expense, currency)}</td>
                      <td className="px-3 py-2 text-right">{formatMoney(p.net, currency)}</td>
                    </>
                  ) : <td colSpan={3} className="px-3 py-2 text-right text-muted-foreground">No transactions recorded</td>}
                  <td className="px-3 py-2 text-right">{p.transactions}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="relative">
          <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="group" aria-label={`Income and expenses by month, ${currency}`}>
            {Array.from({ length: TICKS + 1 }, (_, i) => {
              const value = (maxValue / TICKS) * i;
              return (
                <g key={i}>
                  <line x1={M.left} x2={W - M.right} y1={y(value)} y2={y(value)} stroke={i === 0 ? "var(--viz-axis)" : "var(--viz-grid)"} strokeWidth={1} />
                  <text x={M.left - 8} y={y(value) + 4} textAnchor="end" fontSize={11} fill="var(--viz-muted)">{compactNumber(value)}</text>
                </g>
              );
            })}
            {points.map((p, i) => {
              const cx = M.left + group * i + group / 2;
              const income = Number(p.income);
              const expense = Number(p.expense);
              const summary = p.transactions
                ? `${monthLabel(p.month, true)}: income ${formatMoney(p.income, currency)}, expenses ${formatMoney(p.expense, currency)}`
                : `${monthLabel(p.month, true)}: no transactions recorded`;
              return (
                <g key={p.month} tabIndex={0} role="img" aria-label={summary} className="outline-none"
                   onMouseEnter={() => setActive(i)} onMouseLeave={() => setActive(null)} onFocus={() => setActive(i)} onBlur={() => setActive(null)}>
                  {/* hit target is the whole month slot, far larger than the bars */}
                  <rect x={cx - group / 2} y={M.top} width={group} height={PLOT_H} fill="transparent" />
                  {active === i && <rect x={cx - group / 2 + 2} y={M.top} width={group - 4} height={PLOT_H} fill="var(--viz-grid)" opacity={0.45} rx={4} />}
                  {p.transactions > 0 && income > 0 && <path d={columnPath(cx - barWidth - GAP / 2, y(income), barWidth, M.top + PLOT_H - y(income))} fill="var(--viz-income)" />}
                  {p.transactions > 0 && expense > 0 && <path d={columnPath(cx + GAP / 2, y(expense), barWidth, M.top + PLOT_H - y(expense))} fill="var(--viz-expense)" />}
                  {p.transactions === 0 && <text x={cx} y={y(0) - 6} textAnchor="middle" fontSize={11} fill="var(--viz-muted)">no records</text>}
                  <text x={cx} y={H - 18} textAnchor="middle" fontSize={11} fill="var(--viz-muted)">{monthLabel(p.month)}</text>
                  {p.in_progress && <text x={cx} y={H - 5} textAnchor="middle" fontSize={10} fill="var(--viz-muted)">so far</text>}
                </g>
              );
            })}
          </svg>
          {active !== null && points[active] && (
            <div role="status" className="pointer-events-none absolute top-2 z-10 w-48 -translate-x-1/2 rounded-lg border bg-popover p-3 text-xs text-popover-foreground shadow-md"
                 style={{ left: `${((M.left + group * active + group / 2) / W) * 100}%` }}>
              <p className="mb-1 font-medium">{monthLabel(points[active].month, true)}{points[active].in_progress ? " (so far)" : ""}</p>
              {points[active].transactions ? (
                <dl className="grid grid-cols-[auto_auto] gap-x-3 gap-y-0.5 tabular-nums">
                  <dt className="flex items-center gap-1.5"><span className="size-2 rounded-sm bg-[var(--viz-income)]" aria-hidden />Income</dt><dd className="text-right">{formatMoney(points[active].income, currency)}</dd>
                  <dt className="flex items-center gap-1.5"><span className="size-2 rounded-sm bg-[var(--viz-expense)]" aria-hidden />Expenses</dt><dd className="text-right">{formatMoney(points[active].expense, currency)}</dd>
                  <dt className="text-muted-foreground">Net</dt><dd className="text-right">{formatMoney(points[active].net, currency)}</dd>
                  <dt className="text-muted-foreground">Transactions</dt><dd className="text-right">{points[active].transactions}</dd>
                </dl>
              ) : <p className="text-muted-foreground">No transactions recorded. That is not the same as spending nothing.</p>}
            </div>
          )}
        </div>
      )}
    </figure>
  );
}
