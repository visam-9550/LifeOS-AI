"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { FileSearch, Link2, Scale, Search, Telescope } from "lucide-react";
import { toast } from "sonner";
import { ReportView } from "@/components/research/report-view";
import { EmptyState, ErrorState, LoadingBlock, errorMessage } from "@/components/finance/ui-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { useAsync } from "@/hooks/use-async";
import { useDebounce } from "@/hooks/use-debounce";
import { relativeTime } from "@/lib/format";
import { looksLikeUrl, splitOptions } from "@/lib/research-text";
import { cn } from "@/lib/utils";
import { compareOptions, deleteReport, getReport, getResearchStatus, listReports, readPage, runResearch } from "@/services/research";
import type { ResearchDepth, ResearchReport } from "@/types/research";

type Mode = "ask" | "compare" | "read";
const MODES: { id: Mode; label: string; icon: typeof Search }[] = [
  { id: "ask", label: "Ask a question", icon: Search },
  { id: "compare", label: "Compare", icon: Scale },
  { id: "read", label: "Read a link", icon: Link2 },
];
const DEPTHS: { id: ResearchDepth; label: string; hint: string }[] = [
  { id: "quick", label: "Quick", hint: "1 search, ~10 s" },
  { id: "standard", label: "Standard", hint: "3 searches, ~25 s" },
  { id: "deep", label: "In-depth", hint: "5 searches, ~1 min" },
];
const EXAMPLES = [
  "What are the latest developments in solid-state batteries?",
  "Is intermittent fasting effective for weight loss? What does recent research say?",
  "How do index funds and mutual funds differ in fees in India?",
];

function Elapsed({ label }: { label: string }) {
  const [s, setS] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setS((x) => x + 1), 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <div role="status" aria-live="polite" className="flex flex-col items-center gap-3 rounded-2xl border border-gold/30 bg-ai/40 p-10 text-center">
      <Telescope className="size-8 animate-pulse text-gold-ink" aria-hidden />
      <p className="font-medium">{label}</p>
      <p className="text-sm text-muted-foreground tabular-nums">{s} s · searching the web and checking sources</p>
    </div>
  );
}

function Segmented<T extends string>({ value, options, onChange, label }: { value: T; options: { id: T; label: string; hint?: string }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-1 rounded-lg border bg-card p-0.5 shadow-xs">
      {options.map((o) => (
        <button key={o.id} type="button" role="radio" aria-checked={o.id === value} onClick={() => onChange(o.id)} title={o.hint}
                className={cn("flex-1 rounded-md px-3 py-1.5 text-xs font-medium transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring sm:text-sm",
                  o.id === value ? "bg-charcoal text-[#fafaf9] dark:bg-[#3f3f46]" : "text-muted-foreground hover:bg-muted hover:text-foreground")}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- ask form
function AskPanel({ busy, onRun, prefill }: { busy: boolean; onRun: (run: () => Promise<ResearchReport>, label: string) => void; prefill: { text: string; n: number } }) {
  const [mode, setMode] = useState<Mode>("ask");
  const [question, setQuestion] = useState("");
  const [depth, setDepth] = useState<ResearchDepth>("standard");
  const [recent, setRecent] = useState(false);
  const [options, setOptions] = useState("");
  const [criteria, setCriteria] = useState("");
  const [context, setContext] = useState("");
  const [url, setUrl] = useState("");
  const [urlQuestion, setUrlQuestion] = useState("");
  const [error, setError] = useState<string | null>(null);
  const questionRef = useRef<HTMLTextAreaElement>(null);

  // A suggested question ("Dig deeper", examples) fills the form: adjusted during render, then focused once it is on screen.
  const [seenPrefill, setSeenPrefill] = useState(0);
  if (prefill.n !== seenPrefill) {
    setSeenPrefill(prefill.n);
    setMode("ask");
    setQuestion(prefill.text);
    setError(null);
  }
  useEffect(() => {
    if (prefill.n) questionRef.current?.focus();
  }, [prefill.n]);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (mode === "ask") {
      const q = question.trim();
      if (looksLikeUrl(q)) { setMode("read"); setUrl(q); setQuestion(""); return; }
      if (q.length < 3) return setError("Type a question to research.");
      onRun(() => runResearch(q, depth, recent ? 30 : undefined), depth === "deep" ? "Researching in depth" : "Researching");
    } else if (mode === "compare") {
      const opts = splitOptions(options);
      if (opts.length < 2) return setError("Name at least two different things to compare, separated by commas.");
      if (opts.length > 6) return setError("Compare at most six things at a time.");
      onRun(() => compareOptions(opts, splitOptions(criteria), context.trim()), `Comparing ${opts.join(", ")}`);
    } else {
      if (!looksLikeUrl(url)) return setError("Paste a full link starting with http:// or https://.");
      onRun(() => readPage(url.trim(), urlQuestion.trim()), "Reading the page");
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4 rounded-2xl border bg-card p-4 shadow-xs sm:p-5" aria-label="New research">
      <div role="tablist" aria-label="What to do" className="flex flex-wrap gap-1 border-b">
        {MODES.map(({ id, label, icon: Icon }) => (
          <button key={id} type="button" role="tab" aria-selected={mode === id} onClick={() => { setMode(id); setError(null); }}
                  className={cn("-mb-px inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-sm font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
                    mode === id ? "border-gold text-foreground" : "border-transparent text-muted-foreground hover:text-foreground")}>
            <Icon className="size-4" aria-hidden />{label}
          </button>
        ))}
      </div>

      {mode === "ask" && (
        <div className="space-y-3">
          <Label htmlFor="research-question" className="sr-only">Question</Label>
          <Textarea id="research-question" ref={questionRef} rows={3} maxLength={600} value={question} onChange={(e) => setQuestion(e.target.value)}
                    placeholder="What do you want to find out? e.g. What are the pros and cons of heat pumps in cold climates?"
                    onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit(e); }} />
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <div className="space-y-1 sm:flex-1">
              <Segmented label="Depth" value={depth} options={DEPTHS} onChange={setDepth} />
              <p className="text-xs text-muted-foreground">{DEPTHS.find((d) => d.id === depth)?.hint}</p>
            </div>
            <label className="flex items-center gap-2 text-sm"><Switch checked={recent} onCheckedChange={setRecent} aria-label="Only recent sources" />Last 30 days only</label>
          </div>
        </div>
      )}
      {mode === "compare" && (
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="grid gap-1.5 sm:col-span-2">
            <Label htmlFor="compare-options">Compare</Label>
            <Input id="compare-options" value={options} onChange={(e) => setOptions(e.target.value)} placeholder="Kindle Paperwhite, Kobo Clara BW" maxLength={400} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="compare-criteria">On <span className="font-normal text-muted-foreground">(optional)</span></Label>
            <Input id="compare-criteria" value={criteria} onChange={(e) => setCriteria(e.target.value)} placeholder="price, battery life, screen" maxLength={300} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="compare-context">For <span className="font-normal text-muted-foreground">(optional)</span></Label>
            <Input id="compare-context" value={context} onChange={(e) => setContext(e.target.value)} placeholder="reading in bed, under ₹15,000" maxLength={300} />
          </div>
        </div>
      )}
      {mode === "read" && (
        <div className="grid gap-3">
          <div className="grid gap-1.5">
            <Label htmlFor="read-url">Link</Label>
            <Input id="read-url" type="url" inputMode="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" maxLength={2000} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="read-question">What do you want from it? <span className="font-normal text-muted-foreground">(optional)</span></Label>
            <Input id="read-question" value={urlQuestion} onChange={(e) => setUrlQuestion(e.target.value)} placeholder="Summarise it, or ask something specific" maxLength={400} />
          </div>
        </div>
      )}

      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-muted-foreground">Answers come only from the sources found, and every claim links to its source.</p>
        <Button type="submit" disabled={busy}>
          {mode === "compare" ? <Scale /> : mode === "read" ? <FileSearch /> : <Search />}
          {mode === "compare" ? "Compare" : mode === "read" ? "Read page" : "Research"}
        </Button>
      </div>
    </form>
  );
}

// ---------------------------------------------------------------- history
function History({ activeId, nonce, onOpen }: { activeId?: string; nonce: number; onOpen: (id: string) => void }) {
  const [q, setQ] = useState("");
  const query = useDebounce(q, 300);
  const list = useAsync((signal) => listReports(query, signal), [query, nonce]);
  return (
    <aside className="space-y-3 self-start rounded-2xl border bg-card p-4 shadow-xs lg:sticky lg:top-4" aria-label="Saved research">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold">Saved research</h2>
        {list.data && <span className="text-xs text-muted-foreground">{list.data.total}</span>}
      </div>
      <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search saved research" aria-label="Search saved research" className="h-8" />
      {list.error && !list.data && <ErrorState error={list.error} onRetry={list.reload} />}
      {!list.data && !list.error && <LoadingBlock lines={3} label="Loading saved research" />}
      {list.data && list.data.items.length === 0 && (
        <p className="py-6 text-center text-sm text-muted-foreground">{query ? "Nothing matches that." : "Your research will be saved here."}</p>
      )}
      <ul className="-mx-1 max-h-[60vh] space-y-0.5 overflow-y-auto">
        {list.data?.items.map((r) => (
          <li key={r.id}>
            <button type="button" onClick={() => onOpen(r.id)} aria-current={r.id === activeId ? "true" : undefined}
                    className={cn("w-full rounded-lg px-2 py-2 text-left outline-none transition-colors hover:bg-accent focus-visible:bg-accent",
                      r.id === activeId && "bg-gold/10")}>
              <span className="line-clamp-2 text-sm font-medium">{r.title}</span>
              <span className="mt-0.5 flex items-center gap-1.5 text-[11px] text-muted-foreground">
                {r.kind === "comparison" ? <Scale className="size-3" aria-hidden /> : r.kind === "page" ? <Link2 className="size-3" aria-hidden /> : <Search className="size-3" aria-hidden />}
                {relativeTime(r.created_at)} · {r.sources} sources
              </span>
            </button>
          </li>
        ))}
      </ul>
    </aside>
  );
}

// ---------------------------------------------------------------- page
export function ResearchWorkspace({ reportId }: { reportId?: string }) {
  const router = useRouter();
  const status = useAsync((signal) => getResearchStatus(signal), []);
  const opened = useAsync((signal) => (reportId ? getReport(reportId, signal) : Promise.resolve(null)), [reportId ?? ""]);
  const [fresh, setFresh] = useState<ResearchReport | null>(null);
  const [running, setRunning] = useState<string | null>(null);
  const [failure, setFailure] = useState<unknown>(null);
  const [nonce, setNonce] = useState(0);
  const [prefill, setPrefill] = useState({ text: "", n: 0 });

  const report = fresh && fresh.id === reportId ? fresh : opened.data;

  async function run(job: () => Promise<ResearchReport>, label: string) {
    setRunning(label);
    setFailure(null);
    try {
      const r = await job();
      setFresh(r);
      setNonce((n) => n + 1);
      router.push(`/research/${r.id}`);
    } catch (e) {
      setFailure(e);
    } finally {
      setRunning(null);
    }
  }

  async function remove(id: string) {
    try {
      await deleteReport(id);
      toast.success("Research deleted.");
      setFresh(null);
      setNonce((n) => n + 1);
      router.push("/research");
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  function ask(text: string) {
    setPrefill((p) => ({ text, n: p.n + 1 }));
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  if (status.data && !status.data.available) {
    return (
      <div className="mx-auto max-w-2xl p-4 sm:p-6">
        <EmptyState title="Web research isn't set up yet" hint={status.data.note} />
      </div>
    );
  }

  return (
    <div className="mx-auto grid w-full max-w-6xl gap-4 p-4 sm:p-6 lg:grid-cols-[1fr_280px]">
      <div className="min-w-0 space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-lg font-semibold">Research</h1>
          {status.data?.available && <Badge variant="ai">Live web search</Badge>}
        </div>
        <AskPanel busy={!!running} onRun={(job, label) => void run(job, label)} prefill={prefill} />

        {running && <Elapsed label={`${running}…`} />}
        {!running && failure != null && <ErrorState error={failure} />}
        {!running && reportId && !report && opened.loading && <LoadingBlock lines={5} label="Loading report" />}
        {!running && reportId && !report && opened.error && <ErrorState error={opened.error} onRetry={opened.reload} />}
        {!running && report && (
          <div className="rounded-2xl border bg-card p-4 shadow-xs sm:p-6">
            <ReportView report={report} onAsk={ask} onDelete={() => void remove(report.id)} />
          </div>
        )}
        {!running && !reportId && (
          <div className="space-y-3 rounded-2xl border border-dashed p-6">
            <p className="text-sm font-medium">Try one of these</p>
            <div className="flex flex-col gap-2">
              {EXAMPLES.map((q) => (
                <button key={q} type="button" onClick={() => ask(q)} className="rounded-lg border bg-card px-3 py-2 text-left text-sm transition-colors hover:border-gold/50 hover:bg-accent">{q}</button>
              ))}
            </div>
            <p className="text-xs text-muted-foreground">You can also ask from the Assistant chat, for example “research the best budget laptops for students”.</p>
          </div>
        )}
      </div>
      <History activeId={reportId} nonce={nonce} onOpen={(id) => router.push(`/research/${id}`)} />
    </div>
  );
}
