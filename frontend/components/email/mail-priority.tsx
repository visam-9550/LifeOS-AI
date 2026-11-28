"use client";

import { useMemo, useState } from "react";
import { ChevronDown, ChevronRight, Settings2, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { EmptyState, errorMessage, LoadingBlock, Notes, Spinner } from "@/components/finance/ui-states";
import { ToolbarSelect } from "@/components/finance/fields";
import { MailError } from "@/components/email/mail-error";
import { MailPreferencesContent } from "@/components/email/mail-preferences";
import { PriorityCard } from "@/components/email/mail-priority-card";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { useAsync } from "@/hooks/use-async";
import { countItems, groupByPriority, matchesFilter, PRIORITY_HINT, PRIORITY_LABEL, PRIORITY_STYLE, type DashFilter } from "@/lib/email-priority";
import { cn } from "@/lib/utils";
import { analyzePriority, getPreferences, priorityResults, sendFeedback } from "@/services/email-priority";
import type { FeedbackInput, PrefOption, PriorityList, PriorityResult } from "@/types/email-priority";

const DAYS = [{ value: "3", label: "Last 3 days" }, { value: "7", label: "Last 7 days" }, { value: "14", label: "Last 14 days" }, { value: "30", label: "Last 30 days" }];
const slug = (s: string) => s.trim().toLowerCase().replace(/\s+/g, "_");

/**
 * The Important emails dashboard. What counts as important is decided by the user's own preferences: with preferences set, only mail that matches them is listed
 * (everything else is folded away); without preferences nothing is called important, and the user is asked to set them. Every card says why, suggests a next
 * step and can be corrected (important or not, priority, category, dismiss). Corrections are remembered and are reviewable in Preferences.
 */
export function MailPriority({ accountId, onOpen }: { accountId: string; onOpen: (threadId: string) => void }) {
  const account = accountId || undefined;
  const [days, setDays] = useState("7");
  const [filter, setFilter] = useState<DashFilter>("all");
  const [showDismissed, setShowDismissed] = useState(false);
  const [showLow, setShowLow] = useState(false);
  const [showOthers, setShowOthers] = useState(false);
  const [general, setGeneral] = useState(false);
  const [nonce, setNonce] = useState(0);
  const [prefsNonce, setPrefsNonce] = useState(0);
  const [prefsOpen, setPrefsOpen] = useState(false);
  const [analysing, setAnalysing] = useState(false);
  const [analyseError, setAnalyseError] = useState<unknown>(null);
  const [local, setLocal] = useState<{ key: string; list: PriorityList } | null>(null);

  const key = JSON.stringify([account, days, showDismissed, nonce]);
  const stored = useAsync((signal) => priorityResults({ days: Number(days), includeDismissed: showDismissed, accountId: account }, signal), [account, days, showDismissed, nonce]);
  const prefs = useAsync((signal) => getPreferences(account, signal), [account, prefsNonce]);
  const list = local && local.key === key ? local.list : stored.data;
  const configured = !!list?.configured;

  const categories: PrefOption[] = useMemo(() => {
    const o = prefs.data?.options.categories ?? [];
    const custom = (prefs.data?.custom_categories ?? []).map((c) => ({ key: slug(c), label: c }));
    return [...o, ...custom, { key: "other", label: "Other" }];
  }, [prefs.data]);

  const mutate = (fn: (l: PriorityList) => PriorityList) => { if (list) setLocal({ key, list: fn(list) }); };

  async function analyse(refresh = false) {
    setAnalysing(true);
    setAnalyseError(null);
    try {
      const out = await analyzePriority({ days: Number(days), accountId: account, refresh });
      setLocal({ key, list: out });
      const matching = out.items.filter((i) => i.matches_preferences).length;
      toast.success(!out.items.length ? "No recent messages to rate." : out.configured ? `${matching} of ${out.items.length} recent message${out.items.length === 1 ? "" : "s"} match your preferences.` : `Rated ${out.items.length} message${out.items.length === 1 ? "" : "s"}.`);
    } catch (e) {
      setAnalyseError(e);
    } finally {
      setAnalysing(false);
    }
  }

  async function feedback(item: PriorityResult, input: Omit<FeedbackInput, "message_id">) {
    try {
      const before = prefs.data?.learned.length ?? 0;
      const out = await sendFeedback({ ...input, message_id: item.email_id, account_id: account });
      mutate((l) => {
        const items = l.items.map((i) => (i.email_id === item.email_id ? out.result : i)).filter((i) => showDismissed || !i.dismissed);
        return { ...l, items, counts: countItems(items) };
      });
      if (out.learned.length > before) { toast.success(`Learned: ${out.learned[out.learned.length - 1].note}`); setPrefsNonce((n) => n + 1); }
      else toast.success(input.action === "dismiss" ? "Dismissed. You can restore it from “Show dismissed”." : "Saved.");
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  // With preferences, the dashboard is the mail that matches them; the rest is folded away. Without, there is nothing to match against.
  const all = list?.items ?? [];
  const relevant = configured ? all.filter((i) => i.matches_preferences) : all;
  const others = configured ? all.filter((i) => !i.matches_preferences) : [];
  const items = relevant.filter((i) => matchesFilter(i, filter));
  const counts = countItems(relevant);
  const groups = groupByPriority(items);
  const needsSetup = !!list && !configured && !general;

  const tiles: { id: DashFilter; label: string; value: number; style?: string }[] = [
    { id: "critical", label: "Critical", value: counts.critical, style: PRIORITY_STYLE.critical }, { id: "high", label: "High", value: counts.high, style: PRIORITY_STYLE.high },
    { id: "medium", label: "Medium", value: counts.medium, style: PRIORITY_STYLE.medium }, { id: "low", label: "Low", value: counts.low, style: PRIORITY_STYLE.low },
  ];
  const chips: { id: DashFilter; label: string; value: number }[] = [
    { id: "reply", label: "Need a reply", value: counts.needs_reply }, { id: "action", label: "Need action", value: counts.needs_action },
    { id: "deadline", label: "Have a deadline", value: counts.has_deadline }, { id: "vip", label: "From VIP senders", value: counts.vip_senders },
  ];
  const card = (i: PriorityResult) => <PriorityCard key={i.email_id} item={i} categories={categories} onOpen={onOpen} onFeedback={feedback} />;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">Important emails</h2>
          <p className="text-xs text-muted-foreground">{configured ? "Mail that matches your preferences." : "Tell the AI what matters to you to see your important emails."}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ToolbarSelect label="Period" value={days} onChange={(e) => setDays(e.target.value)} options={DAYS} />
          <Button type="button" variant="outline" onClick={() => setPrefsOpen(true)}><Settings2 />Preferences</Button>
          <Button type="button" disabled={analysing} onClick={() => analyse(false)}>{analysing ? <Spinner label="Reading your recent mail" /> : <><Sparkles />Analyse recent mail</>}</Button>
        </div>
      </div>

      {!!analyseError && <MailError error={analyseError} onRetry={() => analyse(false)} />}

      {stored.loading && !list ? <LoadingBlock label="Loading important emails" lines={4} />
        : stored.error && !list ? <MailError error={stored.error} onRetry={() => setNonce((n) => n + 1)} />
        : needsSetup ? (
          <EmptyState title="Set your preferences to see your important emails"
                      hint="Choose the kinds of email, people, keywords and actions that matter to you. Only mail that matches them is shown here, with why it matters and what to do next."
                      action={(
                        <div className="flex flex-wrap items-center justify-center gap-2">
                          <Button type="button" onClick={() => setPrefsOpen(true)}><Settings2 />Set up my preferences</Button>
                          {all.length > 0 && <Button type="button" variant="ghost" onClick={() => setGeneral(true)}>Show general AI suggestions instead</Button>}
                        </div>
                      )} />
        ) : list && (
          <>
            {!!list.stale && (
              <div role="note" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-primary/30 bg-primary/5 p-3 text-sm">
                <p>{list.stale} email{list.stale === 1 ? " was" : "s were"} rated with your earlier preferences and {list.stale === 1 ? "is" : "are"} not shown. Analyse again to rate {list.stale === 1 ? "it" : "them"} with your current preferences.</p>
                <Button type="button" size="sm" disabled={analysing} onClick={() => analyse(false)}><Sparkles />Analyse now</Button>
              </div>
            )}
            {!configured && (
              <div role="note" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-500/40 bg-amber-500/10 p-3 text-sm">
                <p>These are general AI suggestions, not based on your preferences.</p>
                <Button type="button" size="sm" onClick={() => setPrefsOpen(true)}>Set up my preferences</Button>
              </div>
            )}
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4" role="group" aria-label="Priority levels">
              {tiles.map((t) => (
                <button key={t.id} type="button" aria-pressed={filter === t.id} onClick={() => setFilter(filter === t.id ? "all" : t.id)}
                        className={cn("rounded-xl border p-3 text-left outline-none transition-shadow focus-visible:ring-2 focus-visible:ring-ring bg-card shadow-xs", t.style, filter === t.id && "ring-2 ring-ring")}>
                  <span className="block text-2xl font-semibold leading-none">{t.value}</span>
                  <span className="mt-1 block text-sm font-medium">{t.label}</span>
                  <span className="block text-xs opacity-80">{PRIORITY_HINT[t.id as keyof typeof PRIORITY_HINT]}</span>
                </button>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="More filters">
              <FilterChip active={filter === "all"} onClick={() => setFilter("all")}>All ({relevant.filter((i) => !i.dismissed).length})</FilterChip>
              {chips.map((c) => <FilterChip key={c.id} active={filter === c.id} onClick={() => setFilter(filter === c.id ? "all" : c.id)}>{c.label} ({c.value})</FilterChip>)}
              <label className="ml-auto flex items-center gap-1.5 text-xs text-muted-foreground"><input type="checkbox" checked={showDismissed} onChange={(e) => setShowDismissed(e.target.checked)} />Show dismissed</label>
            </div>

            {relevant.length === 0 ? (
              <EmptyState title={all.length === 0 ? "Nothing rated yet" : "No recent mail matches your preferences"}
                          hint={all.length === 0 ? "Analyse your recent mail and the messages that matter to you appear here, with why they matter and what to do next."
                            : `${all.length} recent message${all.length === 1 ? " was" : "s were"} checked and none matched. Widen the period, or adjust your preferences.`}
                          action={<Button type="button" disabled={analysing} onClick={() => analyse(false)}><Sparkles />Analyse recent mail</Button>} />
            ) : items.length === 0 ? <EmptyState title="Nothing matches this filter" hint="Clear the filter to see everything that matches your preferences." />
            : groups.map((g) => {
              const folded = g.priority === "low" && filter === "all" && !showLow;
              return (
                <section key={g.priority} aria-label={`${PRIORITY_LABEL[g.priority]} priority emails`} className="space-y-2">
                  <h3 className="flex items-center gap-2 text-sm font-semibold">
                    <span className={cn("rounded-full border px-2.5 py-0.5 text-xs", PRIORITY_STYLE[g.priority])}>{PRIORITY_LABEL[g.priority]}</span>
                    <span className="text-muted-foreground">{g.items.length} email{g.items.length === 1 ? "" : "s"}</span>
                    {g.priority === "low" && filter === "all" && (
                      <button type="button" aria-expanded={showLow} onClick={() => setShowLow((s) => !s)} className="ml-1 inline-flex items-center gap-0.5 text-xs font-normal text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring">
                        {showLow ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}{showLow ? "Hide" : "Show"}
                      </button>
                    )}
                  </h3>
                  {!folded && <ul className="space-y-3">{g.items.map(card)}</ul>}
                </section>
              );
            })}

            {others.length > 0 && (
              <section aria-label="Mail that does not match your preferences" className="space-y-2 border-t pt-3">
                <button type="button" aria-expanded={showOthers} onClick={() => setShowOthers((s) => !s)} className="inline-flex items-center gap-1 text-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring">
                  {showOthers ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}Other recent mail that does not match your preferences ({others.length})
                </button>
                {showOthers && <ul className="space-y-3">{others.map(card)}</ul>}
              </section>
            )}
            <p className="text-xs text-muted-foreground" role="status">
              {list.scanned ? `${list.scanned} recent message${list.scanned === 1 ? "" : "s"} checked${list.more_exist ? "; older messages were not checked." : "."}` : "Showing your saved ratings."}
              {" "}<button type="button" onClick={() => analyse(true)} disabled={analysing} className="underline outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring">Re-rate everything</button>
            </p>
            <Notes notes={[list.note]} />
          </>
        )}

      <Dialog open={prefsOpen} onOpenChange={setPrefsOpen}>
        {prefsOpen && <MailPreferencesContent accountId={account} onClose={() => setPrefsOpen(false)} onSaved={() => { setGeneral(false); setPrefsNonce((n) => n + 1); void analyse(true); }} />}
      </Dialog>
    </div>
  );
}

function FilterChip({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" aria-pressed={active} onClick={onClick}
            className={cn("rounded-full border px-3 py-1 text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring", active ? "border-primary bg-primary/15 font-medium" : "text-muted-foreground hover:bg-accent hover:text-foreground")}>
      {children}
    </button>
  );
}
