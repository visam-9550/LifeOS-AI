import type { PrefOption, Priority, PriorityCounts, PriorityResult, SenderKind } from "@/types/email-priority";

export const PRIORITY_LABEL: Record<Priority, string> = { critical: "Critical", high: "High", medium: "Medium", low: "Low" };
export const PRIORITY_HINT: Record<Priority, string> = {
  critical: "Needs immediate attention", high: "Needs a response or action soon", medium: "Worth reviewing", low: "Informational",
};
/** Colour is never the only signal: every badge also spells the level out. */
export const PRIORITY_STYLE: Record<Priority, string> = {
  critical: "border-red-500/40 bg-red-500/15 text-red-700 dark:text-red-300",
  high: "border-amber-500/40 bg-amber-500/15 text-amber-800 dark:text-amber-300",
  medium: "border-sky-500/40 bg-sky-500/15 text-sky-800 dark:text-sky-300",
  low: "border-border bg-muted text-muted-foreground",
};
export const ACTION_LABEL: Record<string, string> = {
  reply: "Needs a reply", approval: "Needs approval", payment: "Needs payment", document_submission: "Needs a document", meeting_request: "Meeting request",
  follow_up: "Needs follow-up", decision: "Needs a decision", deadline: "Has a deadline", review: "Needs your attention", none: "",
};

/** Shown on a card so it is clear why an advert or a newsletter is not treated like a personal email. Personal mail needs no badge. */
export const MAIL_TYPE_LABEL: Record<string, string> = { transactional: "Account / transaction", notification: "Automated update", marketing: "Marketing", newsletter: "Newsletter", social: "Social" };

export type DashFilter = "all" | Priority | "reply" | "action" | "deadline" | "vip";

export function matchesFilter(item: PriorityResult, filter: DashFilter): boolean {
  switch (filter) {
    case "all": return true;
    case "reply": return item.requires_action && item.action_type === "reply";
    case "action": return item.requires_action;
    case "deadline": return !!item.deadline;
    case "vip": return item.sender_importance === "vip";
    default: return item.priority === filter;
  }
}

export function countItems(items: PriorityResult[]): PriorityCounts {
  const live = items.filter((i) => !i.dismissed);
  const count = (p: Priority) => live.filter((i) => i.priority === p).length;
  return {
    critical: count("critical"), high: count("high"), medium: count("medium"), low: count("low"),
    needs_reply: live.filter((i) => i.requires_action && i.action_type === "reply").length, needs_action: live.filter((i) => i.requires_action).length,
    has_deadline: live.filter((i) => i.deadline).length, vip_senders: live.filter((i) => i.sender_importance === "vip").length,
  };
}

const ORDER: Priority[] = ["critical", "high", "medium", "low"];
export function groupByPriority(items: PriorityResult[]): { priority: Priority; items: PriorityResult[] }[] {
  return ORDER.map((priority) => ({ priority, items: items.filter((i) => i.priority === priority) })).filter((g) => g.items.length > 0);
}

export function categoryLabel(key: string, options: PrefOption[]): string {
  const known = options.find((o) => o.key === key);
  if (known) return known.label;
  return key.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

/** How a typed sender should be matched: an address, a whole domain, or a name. */
export function detectSenderKind(value: string): SenderKind {
  const v = value.trim();
  if (/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v)) return "email";
  if (/^@?[a-z0-9-]+(\.[a-z0-9-]+)+$/i.test(v)) return "domain";
  return "name";
}
