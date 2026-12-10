"use client";

import { Fragment } from "react";
import { AlertTriangle, Check, Copy, ExternalLink, Scale, Sparkles, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useCopy } from "@/hooks/use-copy";
import { formatFullDate } from "@/lib/format";
import { parseBlocks, parseInline, reportAsText, type Inline } from "@/lib/research-text";
import { cn } from "@/lib/utils";
import type { ResearchReport, ResearchSource } from "@/types/research";

const KIND_LABEL = { research: "Research", comparison: "Comparison", page: "Page summary" } as const;
const DEPTH_LABEL: Record<string, string> = { quick: "Quick", standard: "Standard", deep: "In-depth", page: "" };

/** One citation marker: a small numbered link that jumps to the source in the list below (title on hover). */
function Cite({ n, sources }: { n: number; sources: Map<number, ResearchSource> }) {
  const s = sources.get(n);
  if (!s) return null;
  return (
    <a href={`#source-${n}`} title={`${s.title} — ${s.domain}`} aria-label={`Source ${n}: ${s.title}`}
       className="mx-0.5 inline-flex h-[1.15rem] min-w-[1.15rem] -translate-y-0.5 items-center justify-center rounded bg-gold/15 px-1 align-middle text-[10px] font-semibold text-gold-ink no-underline tabular-nums transition-colors hover:bg-gold/30 focus-visible:outline-2 focus-visible:outline-ring">
      {n}
    </a>
  );
}

function Inlines({ parts, sources }: { parts: Inline[]; sources: Map<number, ResearchSource> }) {
  return (
    <>
      {parts.map((p, i) =>
        p.t === "cite" ? <Cite key={i} n={p.n} sources={sources} />
          : p.t === "bold" ? <strong key={i} className="font-semibold">{p.v}</strong>
          : <Fragment key={i}>{p.v}</Fragment>)}
    </>
  );
}

export function CitedText({ text, sources, className }: { text: string; sources: Map<number, ResearchSource>; className?: string }) {
  return (
    <div className={cn("space-y-3 leading-relaxed", className)}>
      {parseBlocks(text).map((b, i) =>
        b.type === "p" ? <p key={i}><Inlines parts={b.parts} sources={sources} /></p> : (
          <ul key={i} className="list-disc space-y-1.5 pl-5 marker:text-gold">
            {b.items.map((item, j) => <li key={j}><Inlines parts={item} sources={sources} /></li>)}
          </ul>
        ))}
    </div>
  );
}

function ComparisonTable({ report, sources }: { report: ResearchReport; sources: Map<number, ResearchSource> }) {
  const c = report.comparison!;
  return (
    <div className="space-y-3">
      <div className="overflow-x-auto rounded-xl border">
        <table className="w-full min-w-[32rem] border-collapse text-sm">
          <thead>
            <tr className="bg-muted/60">
              <th scope="col" className="w-40 px-3 py-2.5 text-left text-xs font-semibold text-muted-foreground">Compared on</th>
              {c.rows.map((r) => <th key={r.option} scope="col" className="px-3 py-2.5 text-left font-semibold">{r.option}</th>)}
            </tr>
          </thead>
          <tbody>
            {c.criteria.map((crit, i) => (
              <tr key={crit} className="border-t align-top">
                <th scope="row" className="px-3 py-2.5 text-left text-xs font-medium text-muted-foreground">{crit}</th>
                {c.rows.map((r) => {
                  const cell = r.cells[i] ?? "Not found";
                  const missing = /^not found/i.test(cell.trim());
                  return <td key={r.option} className={cn("px-3 py-2.5", missing && "text-muted-foreground italic")}><Inlines parts={parseInline(cell)} sources={sources} /></td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {c.verdict && (
        <div className="flex gap-3 rounded-xl border border-gold/30 bg-ai/60 p-4 text-sm">
          <Scale className="mt-0.5 size-4 shrink-0 text-gold-ink" aria-hidden />
          <div><p className="mb-1 font-semibold">Which to choose</p><CitedText text={c.verdict} sources={sources} /></div>
        </div>
      )}
    </div>
  );
}

function SourceList({ sources }: { sources: ResearchSource[] }) {
  const cited = sources.filter((s) => s.cited);
  const others = sources.filter((s) => !s.cited);
  const row = (s: ResearchSource) => (
    <li key={s.n} id={`source-${s.n}`} className={cn("flex scroll-mt-24 gap-3 rounded-lg p-2 target:bg-gold/10", !s.cited && "opacity-70")}>
      <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded bg-muted text-xs font-semibold tabular-nums">{s.n}</span>
      <div className="min-w-0 flex-1">
        <a href={s.url} target="_blank" rel="noopener noreferrer nofollow" className="group inline-flex max-w-full items-center gap-1 font-medium hover:underline">
          <span className="truncate">{s.title}</span><ExternalLink className="size-3 shrink-0 text-muted-foreground group-hover:text-foreground" aria-hidden />
        </a>
        <p className="text-xs text-muted-foreground">{s.domain}{s.published ? ` · ${s.published.slice(0, 10)}` : ""}</p>
        {s.snippet && <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">{s.snippet}</p>}
      </div>
    </li>
  );
  return (
    <section aria-labelledby="sources-heading" className="space-y-2">
      <h3 id="sources-heading" className="text-sm font-semibold">Sources <span className="font-normal text-muted-foreground">({cited.length} cited{others.length ? `, ${others.length} also read` : ""})</span></h3>
      <ol className="space-y-1">{cited.map(row)}</ol>
      {others.length > 0 && (
        <details className="group">
          <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">Also searched ({others.length})</summary>
          <ol className="mt-1 space-y-1">{others.map(row)}</ol>
        </details>
      )}
    </section>
  );
}

export function ReportView({ report, onAsk, onDelete }: { report: ResearchReport; onAsk?: (question: string) => void; onDelete?: () => void }) {
  const { copied, copy } = useCopy();
  const sources = new Map(report.sources.map((s) => [s.n, s]));
  return (
    <article className="space-y-6" aria-labelledby="report-title">
      <header className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="ai"><Sparkles className="size-3" aria-hidden />{KIND_LABEL[report.kind]}</Badge>
          {DEPTH_LABEL[report.depth] && <Badge variant="pending">{DEPTH_LABEL[report.depth]}</Badge>}
          <span className="text-xs text-muted-foreground">{formatFullDate(report.created_at)} · {report.sources.length} sources</span>
        </div>
        <h2 id="report-title" className="text-xl font-semibold tracking-tight text-balance">{report.title}</h2>
        <p className="text-sm text-muted-foreground">“{report.question}”</p>
        <div className="flex flex-wrap gap-2 pt-1">
          <Button variant="outline" size="sm" onClick={() => void copy(reportAsText(report))}>{copied ? <Check /> : <Copy />}{copied ? "Copied" : "Copy"}</Button>
          {onDelete && <Button variant="ghost" size="sm" onClick={onDelete}><Trash2 />Delete</Button>}
        </div>
      </header>

      <CitedText text={report.summary} sources={sources} className="text-[15px]" />

      {report.comparison && <ComparisonTable report={report} sources={sources} />}

      {report.key_points.length > 0 && (
        <section className="rounded-xl bg-muted/50 p-4">
          <h3 className="mb-2 text-sm font-semibold">Key points</h3>
          <ul className="list-disc space-y-1.5 pl-5 text-sm marker:text-gold">
            {report.key_points.map((k, i) => <li key={i}><Inlines parts={parseInline(k)} sources={sources} /></li>)}
          </ul>
        </section>
      )}

      {report.sections.map((s, i) => (
        <section key={i} className="space-y-2">
          <h3 className="font-semibold">{s.heading}</h3>
          <CitedText text={s.body} sources={sources} className="text-sm" />
        </section>
      ))}

      {(report.caveats.length > 0 || report.searches_failed > 0) && (
        <section className="space-y-1.5 rounded-xl border border-warning/30 bg-warning/5 p-4 text-sm" aria-label="Keep in mind">
          <p className="flex items-center gap-2 font-semibold"><AlertTriangle className="size-4 text-warning" aria-hidden />Keep in mind</p>
          <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
            {report.searches_failed > 0 && <li>{report.searches_failed} of the web searches failed, so this report may be missing some angles.</li>}
            {report.caveats.map((c, i) => <li key={i}>{c}</li>)}
          </ul>
        </section>
      )}

      {report.sources.length > 0 && <SourceList sources={report.sources} />}

      {onAsk && report.follow_ups.length > 0 && (
        <section className="space-y-2">
          <h3 className="text-sm font-semibold">Dig deeper</h3>
          <div className="flex flex-wrap gap-2">
            {report.follow_ups.map((q) => <Button key={q} variant="secondary" size="sm" className="h-auto whitespace-normal py-1.5 text-left" onClick={() => onAsk(q)}>{q}</Button>)}
          </div>
        </section>
      )}
    </article>
  );
}
