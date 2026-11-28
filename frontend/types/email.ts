// Mirrors backend/app/schemas/mail.py, mail_read.py, mail_analysis.py and the attachment parts of mail_extras.py.
export type AccountStatus = "active" | "needs_reauth";
export type AccountAccess = "read" | "read_write";

export interface Account {
  id: string;
  provider: string;
  email: string;
  name: string | null;
  status: AccountStatus | string;
  access: AccountAccess | string;
  capabilities: string[];
  needs_reauth: boolean;
  connected_at: string | null;
  last_used_at: string | null;
  last_error: string | null;
}
export interface AccountList { items: Account[]; configured: boolean; providers: string[]; max_accounts: number }
export interface AuthorizeOut { authorization_url: string; note: string }

export interface Address { email: string; name: string | null }
export interface Signal { code: string; label: string }
export interface Attachment {
  id: string; message_id: string; filename: string; content_type: string; size: number; warning: string | null; readable: boolean;
}
export interface MessageSummary {
  id: string; thread_id: string; subject: string; sender: Address | null; to: Address[]; date: string | null; snippet: string;
  unread: boolean; starred: boolean; has_attachments: boolean; labels: string[];
}
export interface Message extends MessageSummary {
  cc: Address[]; body_text: string; body_truncated: boolean; attachments: Attachment[]; signals: Signal[]; untrusted_content: boolean; note: string;
}
export interface Thread { id: string; account: string; messages: Message[]; truncated: boolean; note: string }

export type Folder = "inbox" | "sent" | "drafts" | "anywhere";
export interface SearchFilters {
  q: string; sender: string; recipient: string; subject: string; after: string; before: string;
  unread: boolean; starred: boolean; has_attachment: boolean; folder: Folder; account_id: string;
}
export interface SearchOut {
  account: string; items: MessageSummary[]; next_page_token: string | null; estimated_total: number | null; query: Record<string, unknown>; note: string;
}

export interface AttachmentList { message_id: string; items: Attachment[]; note: string }
export interface AttachmentText {
  message_id: string; attachment_id: string; filename: string; text: string; truncated: boolean; untrusted_content: boolean; injection_suspected: boolean; note: string;
}
export interface AttachmentSummary {
  message_id: string; attachment_id: string; filename: string; summary: string; key_points: string[]; injection_suspected: boolean; truncated: boolean; note: string;
}

export interface Participant { email: string; name: string | null; messages_sent: number; is_you: boolean }
export interface Evidence { text: string; quote: string; message_id: string | null; who: string | null; deadline_text: string | null }
export interface ThreadSummary {
  thread_id: string; account: string; topic: string; summary: string; participants: Participant[]; message_count: number;
  first_date: string | null; last_date: string | null; important_messages: Record<string, unknown>[];
  decisions: Evidence[]; questions: Evidence[]; commitments: Evidence[]; deadlines: Evidence[]; pending_responses: Evidence[];
  next_actions: string[]; relevant_dates: string[]; source: Record<string, unknown>; dropped_unsupported: number; truncated: boolean;
  cached: boolean; generated_at: string; origin: string; note: string;
}

export interface Classified {
  message_id: string; thread_id: string; subject: string; sender: string | null; category: string; priority: string; action_required: boolean;
  reason: string; deadline_text: string | null; has_attachments: boolean; attachment_names: string[]; suspicious: boolean;
  signals: Record<string, string>[]; cached: boolean;
}
export interface ClassifyOut { items: Classified[]; categories: string[]; note: string }
export interface ImportantOut { account: string; items: Classified[]; scanned: number; more_exist: boolean; note: string }

export type ActionKind = "commitment" | "request" | "suggestion";
export type ActionStatus = "open" | "converted" | "dismissed";
export interface ActionItem {
  id: string; text: string; kind: ActionKind | string; direction: "mine" | "theirs" | "unclear" | string; quote: string; thread_id: string;
  message_id: string | null; account: string; deadline_text: string | null; deadline_date: string | null; suggested_date_text: string | null;
  responsible: string | null; status: ActionStatus | string; converted_to: Record<string, unknown> | null; created_at: string;
}
export interface ActionList { items: ActionItem[]; thread_id: string | null; new: number; dropped_unsupported: number; already_checked?: boolean; note: string }
/** One pass of the automatic action-item check (each email is checked once; run again while `remaining` > 0). */
export interface ActionScan { account: string | null; conversations: number; checked: number; skipped: number; failed: number; new: number; remaining: number; running: boolean; note: string }
/** Numbers for the folders and tabs; null means not known right now. */
export interface MailCounts {
  account: string;
  mailbox: Partial<Record<"all_mail" | "inbox" | "inbox_unread" | "starred" | "sent" | "drafts", number>>;
  action_items: number | null; drafts: number | null; important: number | null; follow_ups: number | null;
}
export type TaskPriority = "low" | "medium" | "high";
export interface Converted { item: ActionItem; created: Record<string, unknown>; note: string }

export type ReplyTone = "professional" | "formal" | "friendly" | "polite" | "casual" | "persuasive" | "apologetic" | "concise" | "technical";
export type ReplyLength = "short" | "medium" | "detailed";
export type ReplyMode = "generate" | "improve";
