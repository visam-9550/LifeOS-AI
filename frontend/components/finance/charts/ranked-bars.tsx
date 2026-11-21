import { formatMoney } from "@/lib/money";

export interface RankedRow {
  label: string;
  amount: string;
  percent: number;
  detail?: string;
}

/**
 * Part-to-whole as ranked horizontal bars (largest first, one hue): bars on a common baseline compare more exactly than
 * slices. Names and figures are text in ink tokens; the colored bar beside them carries the identity.
 */
export function RankedBars({ rows, currency, caption }: { rows: RankedRow[]; currency: string; caption: string }) {
  const largest = Math.max(...rows.map((r) => Number(r.amount)), 0);
  return (
    <ol className="space-y-3" aria-label={caption}>
      {rows.map((r) => (
        <li key={r.label} className="grid gap-1" title={`${r.label}: ${formatMoney(r.amount, currency)} (${r.percent}%)`}>
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span className="truncate font-medium capitalize">{r.label}</span>
            <span className="shrink-0 tabular-nums text-muted-foreground">{formatMoney(r.amount, currency)} · {r.percent}%</span>
          </div>
          <div className="h-2 w-full rounded-r-[4px] bg-[var(--viz-track)]" aria-hidden>
            <div className="h-2 rounded-r-[4px] bg-[var(--viz-single)]" style={{ width: `${largest ? (Number(r.amount) / largest) * 100 : 0}%` }} />
          </div>
          {r.detail && <p className="text-xs text-muted-foreground">{r.detail}</p>}
        </li>
      ))}
    </ol>
  );
}
