"use client";

import { useState } from "react";
import { ToolbarSelect } from "@/components/finance/fields";
import { RankedBars } from "@/components/finance/charts/ranked-bars";
import { TrendColumns } from "@/components/finance/charts/trend-columns";
import { EmptyState, ErrorState, LoadingBlock, Notes, SectionCard } from "@/components/finance/ui-states";
import { useAsync } from "@/hooks/use-async";
import { formatMoney, signedPercent } from "@/lib/money";
import { getCategoryBreakdown, getSummary, getTrends } from "@/services/finance";
import type { CurrencySummary, PeriodName } from "@/types/finance";

const PERIODS: { value: PeriodName; label: string }[] = [
  { value: "month", label: "This month" }, { value: "last_month", label: "Last month" }, { value: "week", label: "This week" },
  { value: "year", label: "This year" }, { value: "last_year", label: "Last year" },
];

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-xl border bg-background p-4">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <p className="mt-1 text-xl font-semibold sm:text-2xl">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-muted-foreground">{sub}</p>}
    </div>
  );
}

function comparisonText(c: CurrencySummary): string | undefined {
  const change = c.comparison?.expense_change_percent;
  if (change === null || change === undefined || !c.comparison) return undefined;
  const basis = c.comparison.basis === "same_elapsed_days" ? "the same days of the previous period" : "the previous period";
  return `Spending ${signedPercent(change)} vs ${basis}`;
}

export function OverviewTab() {
  const [period, setPeriod] = useState<PeriodName>("month");
  const summary = useAsync((s) => getSummary(period, s), [period]);
  const breakdown = useAsync((s) => getCategoryBreakdown(period, "expense", s), [period]);
  const trends = useAsync((s) => getTrends(6, s), []);
  const data = summary.data;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">Overview</h2>
        <ToolbarSelect label="Period" value={period} onChange={(e) => setPeriod(e.target.value as PeriodName)} options={PERIODS} />
      </div>

      {summary.error && <ErrorState error={summary.error} onRetry={summary.reload} />}
      {!data && summary.loading && <LoadingBlock lines={4} label="Loading your summary" />}

      {data && !data.coverage.has_data && (
        <>
          <EmptyState title={`Nothing recorded for ${data.period.label}`}
                      hint={data.coverage.earliest_record ? "This is not the same as spending nothing: no transactions were entered for this period." : "Record a transaction or upload a statement to see your numbers here."} />
          <Notes notes={data.notes} />
        </>
      )}

      {data?.coverage.has_data && data.currencies.map((c) => {
        const cats = breakdown.data?.currencies.find((x) => x.currency === c.currency);
        const trend = trends.data?.currencies.find((x) => x.currency === c.currency);
        return (
          <SectionCard key={c.currency} title={`${data.period.label.charAt(0).toUpperCase()}${data.period.label.slice(1)} · ${c.currency}`}
                       description={comparisonText(c)}>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
              <Stat label="Income" value={formatMoney(c.income, c.currency)} />
              <Stat label="Expenses" value={formatMoney(c.expense, c.currency)} sub={`${c.transactions} transaction${c.transactions === 1 ? "" : "s"}`} />
              <Stat label="Net cash flow" value={formatMoney(c.net, c.currency)} />
              <Stat label="Savings rate" value={c.savings_rate_percent !== null ? `${c.savings_rate_percent}%` : "—"} sub={c.savings_rate_percent === null ? "Needs recorded income" : undefined} />
              <Stat label="Average per day" value={formatMoney(c.average_daily_expense, c.currency)} sub="Expenses" />
            </div>
            <div className="grid gap-6 lg:grid-cols-2">
              <div className="space-y-3">
                <h3 className="text-sm font-medium">Where the money went</h3>
                {breakdown.loading && !cats ? <LoadingBlock lines={3} label="Loading categories" />
                  : breakdown.error ? <ErrorState error={breakdown.error} onRetry={breakdown.reload} />
                  : cats && cats.rows.length ? (
                    <RankedBars currency={c.currency} caption={`Expenses by category in ${c.currency}`}
                                rows={cats.rows.slice(0, 8).map((r) => ({ label: r.category, amount: r.amount, percent: r.percent,
                                  detail: r.subcategories.length ? r.subcategories.map((s) => `${s.subcategory.replace(/_/g, " ")} ${s.percent}%`).join(" · ") : undefined }))} />
                  ) : <p className="text-sm text-muted-foreground">No expenses recorded in this period.</p>}
              </div>
              <div className="space-y-3">
                <h3 className="text-sm font-medium">Last six months</h3>
                {trends.loading && !trend ? <LoadingBlock lines={3} label="Loading trend" />
                  : trends.error ? <ErrorState error={trends.error} onRetry={trends.reload} />
                  : trend ? <TrendColumns points={trend.points} currency={c.currency} />
                  : <p className="text-sm text-muted-foreground">No trend yet for this currency.</p>}
              </div>
            </div>
          </SectionCard>
        );
      })}
      {data?.coverage.has_data && <Notes notes={data.notes} />}
    </div>
  );
}
