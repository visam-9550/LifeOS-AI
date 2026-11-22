import { apiJson } from "@/services/api-client";
import type {
  AttachmentAdded, ConfirmSend, Draft, DraftCreateInput, DraftGenerateInput, DraftList, DraftPatchInput, FollowUps, History, Insights, Preview,
  MailAccountList, Reconcile, Remind, RemindInput, RewriteInput, SendRequest, Subjects,
} from "@/types/email-drafts";

const enc = encodeURIComponent;
const E = "/email";

// ---------------------------------------------------------------- drafts
export function listDrafts(status?: string, signal?: AbortSignal): Promise<DraftList> {
  return apiJson<DraftList>(`${E}/drafts`, { query: { status }, signal });
}
export function getDraft(id: string, signal?: AbortSignal): Promise<Draft> {
  return apiJson<Draft>(`${E}/drafts/${enc(id)}`, { signal });
}
export function createDraft(input: DraftCreateInput): Promise<Draft> {
  return apiJson<Draft>(`${E}/drafts`, { method: "POST", body: input });
}
export function generateDraft(input: DraftGenerateInput): Promise<Draft> {
  return apiJson<Draft>(`${E}/drafts/generate`, { method: "POST", body: input });
}
export function patchDraft(id: string, input: DraftPatchInput): Promise<Draft> {
  return apiJson<Draft>(`${E}/drafts/${enc(id)}`, { method: "PATCH", body: input });
}
export function deleteDraft(id: string): Promise<void> {
  return apiJson<void>(`${E}/drafts/${enc(id)}`, { method: "DELETE" });
}
export function rewriteDraft(id: string, input: RewriteInput): Promise<Draft> {
  return apiJson<Draft>(`${E}/drafts/${enc(id)}/rewrite`, { method: "POST", body: input });
}
export function suggestSubjects(id: string): Promise<Subjects> {
  return apiJson<Subjects>(`${E}/drafts/${enc(id)}/subjects`, { method: "POST" });
}
export function saveToProvider(id: string): Promise<Draft> {
  return apiJson<Draft>(`${E}/drafts/${enc(id)}/save-to-provider`, { method: "POST" });
}
export function getPreview(id: string, signal?: AbortSignal): Promise<Preview> {
  return apiJson<Preview>(`${E}/drafts/${enc(id)}/preview`, { signal });
}

// ---------------------------------------------------------------- sending
export function requestSend(id: string): Promise<SendRequest> {
  return apiJson<SendRequest>(`${E}/drafts/${enc(id)}/send`, { method: "POST" });
}
export function confirmSend(id: string, executionId: string, planHash: string): Promise<ConfirmSend> {
  return apiJson<ConfirmSend>(`${E}/drafts/${enc(id)}/confirm-send`, { method: "POST", body: { execution_id: executionId, plan_hash: planHash } });
}
export function cancelSend(id: string): Promise<Draft> {
  return apiJson<Draft>(`${E}/drafts/${enc(id)}/cancel`, { method: "POST" });
}
export function reconcileDraft(id: string): Promise<Reconcile> {
  return apiJson<Reconcile>(`${E}/drafts/${enc(id)}/reconcile`, { method: "POST" });
}
export function markUnsent(id: string): Promise<Draft> {
  return apiJson<Draft>(`${E}/drafts/${enc(id)}/mark-unsent`, { method: "POST" });
}

// ---------------------------------------------------------------- attachments
export function uploadDraftAttachment(id: string, file: File): Promise<AttachmentAdded> {
  const body = new FormData();
  body.set("file", file);
  return apiJson<AttachmentAdded>(`${E}/drafts/${enc(id)}/attachments`, { method: "POST", body });
}
export function removeDraftAttachment(id: string, attachmentId: string): Promise<Draft> {
  return apiJson<Draft>(`${E}/drafts/${enc(id)}/attachments/${enc(attachmentId)}`, { method: "DELETE" });
}

// ---------------------------------------------------------------- follow-ups, insights, history
export function getFollowUps(days: number, signal?: AbortSignal): Promise<FollowUps> {
  return apiJson<FollowUps>(`${E}/follow-ups`, { query: { days }, signal });
}
export function remindFollowUp(input: RemindInput): Promise<Remind> {
  return apiJson<Remind>(`${E}/follow-ups/remind`, { method: "POST", body: input });
}
export function getInsights(days: number, signal?: AbortSignal): Promise<Insights> {
  return apiJson<Insights>(`${E}/insights`, { query: { days }, signal });
}
export function getHistory(action?: string, limit = 50, signal?: AbortSignal): Promise<History> {
  return apiJson<History>(`${E}/history`, { query: { limit, action }, signal });
}

// ---------------------------------------------------------------- accounts (for the draft account selector)
export function listMailAccounts(signal?: AbortSignal): Promise<MailAccountList> {
  return apiJson<MailAccountList>(`${E}/accounts`, { signal });
}
