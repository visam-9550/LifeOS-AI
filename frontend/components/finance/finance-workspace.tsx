"use client";

import { useRef } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { BudgetsTab } from "@/components/finance/budgets-tab";
import { CategoriesTab } from "@/components/finance/categories-tab";
import { GoalsTab } from "@/components/finance/goals-tab";
import { InsightsTab } from "@/components/finance/insights-tab";
import { OverviewTab } from "@/components/finance/overview-tab";
import { StatementsTab } from "@/components/finance/statements-tab";
import { TransactionsTab } from "@/components/finance/transactions-tab";
import { cn } from "@/lib/utils";

const TABS = [
  { id: "overview", label: "Overview", Panel: OverviewTab },
  { id: "transactions", label: "Transactions", Panel: TransactionsTab },
  { id: "budgets", label: "Budgets", Panel: BudgetsTab },
  { id: "goals", label: "Goals", Panel: GoalsTab },
  { id: "statements", label: "Statements", Panel: StatementsTab },
  { id: "insights", label: "Insights", Panel: InsightsTab },
  { id: "categories", label: "Categories", Panel: CategoriesTab },
] as const;

export function FinanceWorkspace() {
  const router = useRouter();
  const params = useSearchParams();
  const list = useRef<HTMLDivElement>(null);
  const active = TABS.find((t) => t.id === params.get("tab")) ?? TABS[0];

  function select(id: string) {
    router.replace(id === "overview" ? "/finance" : `/finance?tab=${id}`, { scroll: false });
  }

  function onKeyDown(event: React.KeyboardEvent, index: number) {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!step && event.key !== "Home" && event.key !== "End") return;
    event.preventDefault();
    const next = event.key === "Home" ? 0 : event.key === "End" ? TABS.length - 1 : (index + step + TABS.length) % TABS.length;
    select(TABS[next].id);
    list.current?.querySelectorAll<HTMLElement>('[role="tab"]')[next]?.focus();
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-4 sm:p-8">
      <header className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Finance</h1>
        <p className="text-sm text-muted-foreground">Everything here comes from the transactions you recorded or imported. Nothing is estimated, and no money is ever moved.</p>
      </header>

      <div ref={list} role="tablist" aria-label="Finance sections" className="flex gap-1 overflow-x-auto border-b">
        {TABS.map((tab, i) => (
          <button key={tab.id} id={`tab-${tab.id}`} role="tab" type="button" aria-selected={tab.id === active.id} aria-controls={`panel-${tab.id}`}
                  tabIndex={tab.id === active.id ? 0 : -1} onClick={() => select(tab.id)} onKeyDown={(e) => onKeyDown(e, i)}
                  className={cn("-mb-px shrink-0 border-b-2 px-3 py-2 text-sm font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
                    tab.id === active.id ? "border-primary text-foreground" : "border-transparent text-muted-foreground hover:text-foreground")}>
            {tab.label}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`panel-${active.id}`} aria-labelledby={`tab-${active.id}`} tabIndex={0} className="outline-none">
        <active.Panel />
      </div>
    </div>
  );
}
