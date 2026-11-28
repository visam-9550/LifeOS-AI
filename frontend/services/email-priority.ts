import { apiJson } from "@/services/api-client";
import type { FeedbackInput, FeedbackOut, Preferences, PreferencesOut, PriorityList } from "@/types/email-priority";

const P = "/email/priority";

export function getPreferences(accountId?: string, signal?: AbortSignal): Promise<PreferencesOut> {
  return apiJson<PreferencesOut>(`${P}/preferences`, { query: { account_id: accountId }, signal });
}
export function savePreferences(prefs: Preferences, accountId?: string): Promise<PreferencesOut> {
  return apiJson<PreferencesOut>(`${P}/preferences`, { method: "PUT", query: { account_id: accountId }, body: prefs });
}
/** Rate recent inbox mail against the saved preferences (a bounded scan). Reads mail and stores short verdicts; nothing in the mailbox changes. */
export function analyzePriority(opts: { days?: number; limit?: number; messageIds?: string[]; accountId?: string; refresh?: boolean } = {}): Promise<PriorityList> {
  return apiJson<PriorityList>(`${P}/analyze`, {
    method: "POST",
    body: { days: opts.days ?? 7, limit: opts.limit ?? 30, refresh: !!opts.refresh, ...(opts.messageIds ? { message_ids: opts.messageIds } : {}), ...(opts.accountId ? { account_id: opts.accountId } : {}) },
  });
}
/** Stored verdicts, without asking the model again. */
export function priorityResults(opts: { days?: number; includeDismissed?: boolean; accountId?: string } = {}, signal?: AbortSignal): Promise<PriorityList> {
  return apiJson<PriorityList>(`${P}/results`, { query: { days: opts.days ?? 14, include_dismissed: opts.includeDismissed, account_id: opts.accountId }, signal });
}
export function sendFeedback(input: FeedbackInput): Promise<FeedbackOut> {
  return apiJson<FeedbackOut>(`${P}/feedback`, { method: "POST", body: input });
}
/** One learned item (kind + key), or everything learned when both are left out. */
export function forgetLearned(opts: { kind?: "sender" | "category"; key?: string; accountId?: string } = {}): Promise<PreferencesOut> {
  return apiJson<PreferencesOut>(`${P}/learned`, { method: "DELETE", query: { kind: opts.kind, key: opts.key, account_id: opts.accountId } });
}
