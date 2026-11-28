// Mirrors backend/app/schemas/mail_priority.py (personalised important mail).

export type Priority = "critical" | "high" | "medium" | "low";
export const PRIORITIES: Priority[] = ["critical", "high", "medium", "low"];

export interface PrefOption { key: string; label: string }
export type SenderKind = "email" | "domain" | "name";
export type SenderRole = "manager" | "client" | "colleague" | "customer" | "family" | "other";
export interface SenderPref { kind: SenderKind; value: string; role: SenderRole; vip: boolean }

/** What the user can change (the body of PUT /priority/preferences). */
export interface Preferences {
  categories: string[];
  custom_categories: string[];
  senders: SenderPref[];
  keywords: string[];
  priority_notes: Partial<Record<Priority, string>>;
  action_types: string[];
  exclusions: string[];
  custom_exclusions: string[];
  reply_name: string | null;
  reply_signature: string | null;
  learning_enabled: boolean;
}

export interface LearnedItem { kind: "sender" | "category"; key: string; direction: "up" | "down"; up: number; down: number; applied: boolean; note: string }

export interface PreferencesOut extends Preferences {
  account: string;
  configured: boolean;
  version: number;
  options: { categories: PrefOption[]; actions: PrefOption[]; exclusions: PrefOption[]; default_priority_notes: Record<string, string> };
  learned: LearnedItem[];
  updated_at: string | null;
  note: string;
}

export type MailType = "personal" | "transactional" | "notification" | "marketing" | "newsletter" | "social";
export type SenderImportance = "vip" | "high" | "normal" | "low";
export interface PriorityResult {
  email_id: string;
  thread_id: string;
  subject: string;
  sender_name: string | null;
  sender_email: string | null;
  received_at: string | null;
  has_attachments: boolean;
  is_important: boolean;
  priority: Priority;
  category: string;
  sender_importance: SenderImportance;
  requires_action: boolean;
  action_type: string;
  deadline: string | null;
  summary: string;
  importance_reason: string;
  recommended_action: string;
  confidence: number;
  mail_type: MailType;
  matches_preferences: boolean; // true only when the email matches something the user said matters (always false until preferences are set)
  signals: string[];
  suspicious: boolean;
  user_corrected: boolean;
  dismissed: boolean;
  analyzed_at: string | null;
}
export interface PriorityCounts { critical: number; high: number; medium: number; low: number; needs_reply: number; needs_action: number; has_deadline: number; vip_senders: number }
export interface PriorityList { account: string; items: PriorityResult[]; counts: PriorityCounts; scanned: number; more_exist: boolean; configured: boolean; stale?: number; note: string }

export type FeedbackAction = "mark_important" | "mark_not_important" | "change_priority" | "dismiss" | "correct_category" | "restore";
export interface FeedbackInput { message_id: string; action: FeedbackAction; priority?: Priority; category?: string; account_id?: string }
export interface FeedbackOut { result: PriorityResult; learned: LearnedItem[]; note: string }
