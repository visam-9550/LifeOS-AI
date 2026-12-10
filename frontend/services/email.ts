import { apiJson } from "@/services/api-client";
import type { Draft } from "@/types/email-drafts";
import type {
  AccountAccess, AccountList, ActionItem, ActionList, ActionScan, ActionStatus, AttachmentList, AttachmentSummary, AttachmentText, AuthorizeOut, ClassifyOut,
  Converted, ImportantOut, MailCounts, Message, ReplyLength, ReplyMode, ReplyTone, SearchOut, TaskPriority, Thread, ThreadSummary,
} from "@/types/email";

const enc = encodeURIComponent;
export const E = "/email";
type Query = Record<string, string | number | boolean | null | undefined>;

// ---------------------------------------------------------------- accounts
export function listAccounts(signal?: AbortSignal): Promise<AccountList> {
  return apiJson<AccountList>(`${E}/accounts`, { signal });
}
export function authorizeGmail(access: AccountAccess, returnTo = "/email"): Promise<AuthorizeOut> {
  return apiJson<AuthorizeOut>(`${E}/oauth/gmail/authorize`, { query: { access, return_to: returnTo } });
}
export function disconnectAccount(id: string): Promise<void> {
  return apiJson<void>(`${E}/accounts/${enc(id)}`, { method: "DELETE" });
}

// ---------------------------------------------------------------- search, messages, threads
export function searchMail(query: Query, signal?: AbortSignal): Promise<SearchOut> {
  return apiJson<SearchOut>(`${E}/search`, { query, signal });
}
export function getMessage(id: string, accountId?: string, signal?: AbortSignal): Promise<Message> {
  return apiJson<Message>(`${E}/messages/${enc(id)}`, { query: { account_id: accountId }, signal });
}
export function getThread(id: string, accountId?: string, signal?: AbortSignal): Promise<Thread> {
  return apiJson<Thread>(`${E}/threads/${enc(id)}`, { query: { account_id: accountId }, signal });
}
export function listAttachments(messageId: string, accountId?: string, signal?: AbortSignal): Promise<AttachmentList> {
  return apiJson<AttachmentList>(`${E}/messages/${enc(messageId)}/attachments`, { query: { account_id: accountId }, signal });
}
export function readAttachmentText(messageId: string, attachmentId: string, accountId?: string, signal?: AbortSignal): Promise<AttachmentText> {
  return apiJson<AttachmentText>(`${E}/messages/${enc(messageId)}/attachments/${enc(attachmentId)}/text`, { query: { account_id: accountId }, signal });
}
export function summarizeAttachment(messageId: string, attachmentId: string, accountId?: string): Promise<AttachmentSummary> {
  return apiJson<AttachmentSummary>(`${E}/messages/${enc(messageId)}/attachments/${enc(attachmentId)}/summarize`, { method: "POST", query: { account_id: accountId } });
}

// ---------------------------------------------------------------- understanding mail
export function summarizeThread(threadId: string, opts: { accountId?: string; refresh?: boolean } = {}): Promise<ThreadSummary> {
  return apiJson<ThreadSummary>(`${E}/threads/${enc(threadId)}/summarize`, {
    method: "POST", body: { ...(opts.accountId ? { account_id: opts.accountId } : {}), refresh: !!opts.refresh },
  });
}
export function classifyMessages(messageIds: string[], accountId?: string): Promise<ClassifyOut> {
  return apiJson<ClassifyOut>(`${E}/classify`, { method: "POST", body: { message_ids: messageIds.slice(0, 20), ...(accountId ? { account_id: accountId } : {}) } });
}
export function importantMail(opts: { days?: number; limit?: number; accountId?: string } = {}, signal?: AbortSignal): Promise<ImportantOut> {
  return apiJson<ImportantOut>(`${E}/important`, { query: { days: opts.days, limit: opts.limit, account_id: opts.accountId }, signal });
}
/** `auto`: opening a conversation. The server skips it when every email in it was already checked (no model call). */
export function extractActions(threadId: string, accountId?: string, auto = false): Promise<ActionList> {
  return apiJson<ActionList>(`${E}/extract-actions`, { method: "POST", body: { thread_id: threadId, auto, ...(accountId ? { account_id: accountId } : {}) } });
}
export function scanActionItems(opts: { days?: number; limit?: number; accountId?: string } = {}): Promise<ActionScan> {
  return apiJson<ActionScan>(`${E}/action-items/scan`, { method: "POST", body: { days: opts.days ?? 14, limit: opts.limit ?? 10, ...(opts.accountId ? { account_id: opts.accountId } : {}) } });
}
export function getMailCounts(opts: { accountId?: string; refresh?: boolean } = {}, signal?: AbortSignal): Promise<MailCounts> {
  return apiJson<MailCounts>(`${E}/counts`, { query: { account_id: opts.accountId, refresh: opts.refresh || undefined }, signal });
}

// ---------------------------------------------------------------- action items
export function listActionItems(opts: { status?: ActionStatus; threadId?: string } = {}, signal?: AbortSignal): Promise<ActionList> {
  return apiJson<ActionList>(`${E}/action-items`, { query: { status: opts.status, thread_id: opts.threadId }, signal });
}
export function dismissActionItem(id: string): Promise<ActionItem> {
  return apiJson<ActionItem>(`${E}/action-items/${enc(id)}/dismiss`, { method: "POST" });
}
export function actionItemToTask(id: string, body: { due_date?: string; priority?: TaskPriority } = {}): Promise<Converted> {
  return apiJson<Converted>(`${E}/action-items/${enc(id)}/to-task`, { method: "POST", body });
}
export function actionItemToReminder(id: string, remindAt: string): Promise<Converted> {
  return apiJson<Converted>(`${E}/action-items/${enc(id)}/to-reminder`, { method: "POST", body: { remind_at: remindAt } });
}
/** Adds the item to Google Calendar (all day on the email's deadline unless `start` is given). 409 when Calendar is not connected. */
export function actionItemToEvent(id: string, body: { start?: string; duration_minutes?: number } = {}): Promise<Converted> {
  return apiJson<Converted>(`${E}/action-items/${enc(id)}/to-event`, { method: "POST", body });
}

// ---------------------------------------------------------------- drafts (PART B owns the full draft types)
export function generateReplyDraft(body: {
  thread_id: string; instruction?: string; tone: ReplyTone; length?: ReplyLength; reply_all: boolean; account_id?: string;
  mode?: ReplyMode; user_content?: string; custom_tone?: string;
}): Promise<Draft> {
  const { instruction, user_content, custom_tone, ...rest } = body;
  return apiJson<Draft>(`${E}/drafts/generate`, {
    method: "POST",
    body: {
      kind: "reply", ...rest, ...(instruction?.trim() ? { instruction: instruction.trim() } : {}),
      ...(user_content?.trim() ? { user_content: user_content.trim() } : {}), ...(custom_tone?.trim() ? { custom_tone: custom_tone.trim() } : {}),
    },
  });
}
