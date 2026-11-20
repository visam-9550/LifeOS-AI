"use client";

import { useState } from "react";
import { ChevronDown, ChevronRight, Cpu, Info } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { agentLabel, intentLabel, statusLabel } from "@/lib/format";
import type { IntentAnalysis } from "@/types";

interface Props {
  analysis: IntentAnalysis;
  /** Confidence is only shown when the user opted in; it is a model estimate, not a probability. */
  showConfidence?: boolean;
  defaultExpanded?: boolean;
}

export function AiAnalysis({ analysis, showConfidence = false, defaultExpanded = false }: Props) {
  const [open, setOpen] = useState(defaultExpanded);
  const [whyOpen, setWhyOpen] = useState(defaultExpanded);
  const status = statusLabel(analysis.execution_status);
  const confidence = typeof analysis.confidence === "number" ? Math.round(analysis.confidence * 100) : null;

  return (
    <Collapsible open={open} onOpenChange={setOpen} className="mt-3 rounded-xl border bg-muted/40 text-sm" data-testid="ai-analysis">
      <CollapsibleTrigger className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left font-medium outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring">
        {open ? <ChevronDown className="size-4" aria-hidden /> : <ChevronRight className="size-4" aria-hidden />}
        <Cpu className="size-4 text-primary" aria-hidden />
        AI Analysis
        <Badge variant="accent" className="ml-auto">{intentLabel(analysis.primary_intent)}</Badge>
      </CollapsibleTrigger>
      <CollapsibleContent className="space-y-3 px-3 pt-1 pb-3">
        <Row label="Primary intent"><Badge>{analysis.primary_intent}</Badge></Row>
        <Row label="Detected intents">
          <ul className="flex flex-wrap gap-1.5" aria-label="Detected intents">
            {analysis.intents.map((i) => <li key={i}><Badge variant="secondary">{i}</Badge></li>)}
          </ul>
        </Row>
        <Row label="Selected agents">
          <ul className="flex flex-wrap gap-1.5" aria-label="Selected agents">
            {analysis.target_agents.map((a) => <li key={a}><Badge variant="outline">{agentLabel(a)}</Badge></li>)}
          </ul>
        </Row>
        {analysis.extracted_entities && analysis.extracted_entities.length > 0 && (
          <Row label="Details found">
            <ul className="flex flex-wrap gap-1.5">
              {analysis.extracted_entities.map((e, idx) => (
                <li key={`${e.name}-${idx}`}><Badge variant="outline" className="font-normal"><span className="text-muted-foreground">{e.name}:</span> {e.value}</Badge></li>
              ))}
            </ul>
          </Row>
        )}

        <Collapsible open={whyOpen} onOpenChange={setWhyOpen}>
          <CollapsibleTrigger className="flex items-center gap-1.5 rounded-md text-xs font-medium text-primary outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring">
            {whyOpen ? <ChevronDown className="size-3.5" aria-hidden /> : <ChevronRight className="size-3.5" aria-hidden />}
            Why this intent?
          </CollapsibleTrigger>
          <CollapsibleContent>
            <p className="mt-1.5 rounded-lg bg-background px-3 py-2 text-sm leading-relaxed">{analysis.intent_reason}</p>
          </CollapsibleContent>
        </Collapsible>

        {status && <Row label="Status"><span className="text-sm">{status}</span></Row>}
        {showConfidence && confidence !== null && (
          <Row label="Model estimate">
            <div className="flex items-center gap-2" title="A signal estimated by the model; not a calibrated probability.">
              <div className="h-1.5 w-24 overflow-hidden rounded-full bg-border" role="presentation">
                <div className="h-full bg-primary" style={{ width: `${confidence}%` }} />
              </div>
              <span>{confidence}%</span>
              <Info className="size-3.5 text-muted-foreground" aria-label="Model-estimated signal, not a calibrated probability" />
            </div>
          </Row>
        )}
      </CollapsibleContent>
    </Collapsible>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-1 sm:grid-cols-[8.5rem_1fr] sm:items-center">
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      <div>{children}</div>
    </div>
  );
}
