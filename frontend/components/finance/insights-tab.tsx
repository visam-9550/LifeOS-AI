"use client";

import { useState } from "react";
import { ChevronDown, Info, Lightbulb, Sparkles, TriangleAlert, X } from "lucide-react";
import { toast } from "sonner";
import { ToolbarSelect } from "@/components/finance/fields";
import { EmptyState, ErrorState, LoadingBlock, Notes, Spinner, errorMessage } from "@/components/finance/ui-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useAsync } from "@/hooks/use-async";
import { dismissInsight, getInsights } from "@/services/finance";
import type { Insight } from "@/types/finance";

// Severity is always icon + label, never colour alone.
const SEVERITY = {
  info: { Icon: Info, label: "For your information" },
  notice: { Icon: Lightbulb, label: "Worth a look" },
  warning: { Icon: TriangleAlert, label: "Needs attention" },
} as const;

export function InsightsTab() {
  const [period, setPeriod] = useState<"month" | "last_month">("month");
  const [explain, setExplain] = useState(false);
  const data = useAsync((s) => getInsights(period, explain, false, s), [period, explain]);
  const insights = data.data?.insights ?? [];

  async function dismiss(id: string) {
    try {
      await dismissInsight(id);
      toast.success("Dismissed");
      data.reload();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">Insights</h2>
        <div className="flex flex-wrap items-center gap-3">
          <ToolbarSelect label="Insights period" value={period} onChange={(e) => setPeriod(e.target.value as typeof period)} options={[{ value: "month", label: "This month" }, { value: "last_month", label: "Last month" }]} />
          <Button variant={explain ? "default" : "outline"} size="sm" aria-pressed={explain} onClick={() => setExplain(!explain)}>
            <Sparkles />{explain ? "Plain wording" : "Explain with AI"}
          </Button>
        </div>
      </div>
      <p className="text-sm text-muted-foreground">Every insight is calculated from your recorded transactions. The AI option only rewords what was calculated: it cannot add numbers.</p>

      {data.error && <ErrorState error={data.error} onRetry={data.reload} />}
      {!data.data && data.loading && <LoadingBlock lines={3} label="Calculating insights" />}
      {data.data && data.loading && <Spinner label="Updating…" />}
      {data.data && insights.length === 0 && <EmptyState title="Nothing to flag" hint="Either your spending looks steady, or there isn't enough recorded data yet to say anything reliable." />}

      <ul className="grid gap-4">
        {insights.map((i) => <InsightCard key={i.id} insight={i} onDismiss={() => void dismiss(i.id)} />)}
      </ul>
      {data.data && <Notes notes={data.data.notes} />}
    </div>
  );
}

function InsightCard({ insight: i, onDismiss }: { insight: Insight; onDismiss: () => void }) {
  const [open, setOpen] = useState(false);
  const { Icon, label } = SEVERITY[i.severity];
  const support = Object.entries(i.supporting_data);
  return (
    <li className="space-y-3 rounded-2xl border bg-card p-5 shadow-xs">
      <div className="flex items-start justify-between gap-3">
        <div className="space-y-1">
          <p className="flex items-center gap-2 text-xs font-medium text-muted-foreground"><Icon className="size-4" aria-hidden />{label}<Badge variant="outline">{i.confidence} confidence</Badge></p>
          <h3 className="font-semibold">{i.title}</h3>
        </div>
        <Button variant="ghost" size="icon-sm" aria-label={`Dismiss: ${i.title}`} onClick={onDismiss}><X /></Button>
      </div>
      <p className="text-sm">{i.explanation ?? i.summary}</p>
      {i.explanation && i.explanation_source === "llm" && <p className="text-xs text-muted-foreground">Reworded by AI from the figures below.</p>}
      <Button variant="ghost" size="sm" aria-expanded={open} onClick={() => setOpen(!open)}><ChevronDown className={open ? "rotate-180" : ""} />How this was worked out</Button>
      {open && (
        <div className="space-y-3 rounded-xl bg-muted/40 p-4 text-sm">
          <p>{i.calculation}</p>
          {support.length > 0 && (
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
              {support.map(([k, v]) => (
                <div key={k} className="contents"><dt className="text-muted-foreground">{k.replace(/_/g, " ")}</dt><dd className="break-words">{typeof v === "object" ? JSON.stringify(v) : String(v)}</dd></div>
              ))}
            </dl>
          )}
          {i.limitations.length > 0 && <Notes notes={i.limitations} />}
          <p className="text-xs text-muted-foreground">Period: {i.period.label}</p>
        </div>
      )}
    </li>
  );
}
