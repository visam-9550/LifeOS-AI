// Mirrors backend/app/schemas/mail_drafts.py, mail_send.py, mail_extras.py and the history shapes in mail_read.py (docs/module5-api.md).

export type Tone = "professional" | "formal" | "friendly" | "concise" | "persuasive" | "polite" | "technical" | "casual" | "apologetic";
export type Length = "short" | "medium" | "long";
export type DraftStatus = "GENERATED" | "PENDING_REVIEW" | "APPROVED" | "SENDING" | "SENT" | "FAILED" | "CANCELLED" | "UNKNOWN";
export type DraftOrigin = "ai_generated" | "user_written" | "ai_rewritten";
export type DraftKind = "new" | "reply" | "followup";
export type RewriteMode = "grammar" | "tone" | "shorten" | "expand" | "custom";
export type SendOutcome = "sent" | "failed" | "unknown" | "not_sent";

export interface Recipient { email: string; name?: string | null }
export interface AttachmentRef { id: string; filename: string; content_type: string; size: number; warning?: string | null }
export interface Issue { code: string; message: string; blocking: boolean }

export interface DraftStructure { greeting: string; body: string[]; closing: string | null; signature: string }

export interface Draft {
  id: string;
  status: DraftStatus | string;
  origin: DraftOrigin | string;
  kind: string;
  account?: string | null;
  account_id?: string | null;
  to: Recipient[];
  cc: Recipient[];
  bcc: Recipient[];
  subject: string;
  body: string;
  thread_id?: string | null;
  tone?: string | null;
  reply_mode?: string | null; // generate | improve (AI-written replies)
  structure?: DraftStructure | null; // how an AI-written email is laid out; null once the text was edited by hand
  attachments: AttachmentRef[];
  warnings: string[];
  open_questions: string[];
  issues: Issue[];
  ready_to_send: boolean;
  editable: boolean;
  can_restore_previous: boolean;
  version: number;
  content_hash: string;
  provider_saved: boolean;
  provider_stale: boolean;
  sent_at?: string | null;
  provider_message_id?: string | null;
  send_outcome?: string | null;
  send_error?: string | null;
  execution_id?: string | null;
  source?: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface DraftList { items: Draft[]; note: string }
export interface Subjects { subjects: string[]; note: string }

export interface DraftCreateInput {
  to?: string[]; cc?: string[]; bcc?: string[]; subject?: string; body?: string; account_id?: string | null; thread_id?: string | null;
}
export interface DraftGenerateInput {
  kind: DraftKind; instruction: string; tone: Tone; length: Length; to?: string[]; subject?: string | null; thread_id?: string | null;
  reply_all?: boolean; action_item_id?: string | null; account_id?: string | null;
}
export interface DraftPatchInput {
  to?: string[]; cc?: string[]; bcc?: string[]; subject?: string; body?: string; account_id?: string | null; restore_previous?: boolean;
}
export interface RewriteInput { mode: RewriteMode; tone?: Tone | null; instruction?: string | null }

export interface RenderedDraft {
  from?: string | null;
  to: string[];
  cc: string[];
  bcc: string[];
  subject: string;
  body: string;
  attachments: { filename: string; size: number }[];
  in_reply_to_thread?: string | null;
}
export interface Preview {
  draft: Draft;
  from_address: string | null;
  rendered: RenderedDraft;
  issues: Issue[];
  ready_to_send: boolean;
  note: string;
}

// ---------------------------------------------------------------- sending (Module 2 execution + plan hash)
export interface ExecutionStep { step_id: string; action: string; description: string; status: string; summary?: string | null; error_message?: string | null }
export interface Execution {
  id: string;
  status: string;
  requires_confirmation: boolean;
  plan_hash?: string | null;
  confirmation_expires_at?: string | null;
  steps: ExecutionStep[];
  error_code?: string | null;
  error_message?: string | null;
  created_at: string;
}
export interface SendRequest { draft: Draft; execution: Execution; plan_hash?: string | null; summary: string; note: string }
export interface ConfirmSend { draft: Draft; execution: Execution; outcome: SendOutcome | string; message: string }
export interface Reconcile { draft: Draft; found: boolean; message: string; details: Record<string, unknown> }

export interface DraftAttachment { id: string; filename: string; content_type: string; size: number; scan_status: string; scan_engine: string; note: string }
export interface AttachmentAdded { draft: Draft; attachment: DraftAttachment }

// ---------------------------------------------------------------- follow-ups
export interface FollowUpItem {
  thread_id: string;
  subject: string;
  other_party?: string | null;
  direction: string;
  last_message_id: string;
  last_message_date?: string | null;
  days_waiting: number;
  snippet: string;
  has_reminder: boolean;
}
export interface CommitmentItem { id: string; text: string; thread_id: string; deadline_text?: string | null; deadline_date?: string | null; overdue: boolean }
export interface FollowUps {
  account: string;
  days: number;
  awaiting_your_reply: FollowUpItem[];
  awaiting_their_reply: FollowUpItem[];
  your_open_commitments: CommitmentItem[];
  scanned_threads: number;
  more_exist: boolean;
  note: string;
}
export interface RemindInput { thread_id: string; remind_at: string; account_id?: string | null }
export interface Remind { item_id: string; reminder_id: string | null; already_existed: boolean; note: string }

// ---------------------------------------------------------------- insights and history
export interface SenderStat { email: string; name?: string | null; messages: number }
export interface DayCount { date?: string; day?: string; count?: number; messages?: number; [key: string]: unknown }
export interface Insights {
  account: string;
  days: number;
  scanned: number;
  more_exist: boolean;
  unread: number;
  with_attachments_estimate: number | null;
  top_senders: SenderStat[];
  by_weekday: Record<string, number>;
  by_day: DayCount[];
  classified: number;
  by_category: Record<string, number>;
  by_priority: Record<string, number>;
  drafts: Record<string, number>;
  action_items: Record<string, number>;
  note: string;
}
export interface HistoryItem {
  id: string;
  action: string;
  status: string;
  account?: string | null;
  error_category?: string | null;
  latency_ms: number;
  created_at: string;
  message_id?: string | null;
  thread_id?: string | null;
  draft_id?: string | null;
  execution_id?: string | null;
}
export interface History { items: HistoryItem[]; note: string }

// ---------------------------------------------------------------- accounts (only what the draft account selector needs)
export interface MailAccount { id: string; email: string; status: string; access: string; needs_reauth: boolean; capabilities: string[] }
export interface MailAccountList { items: MailAccount[] }
