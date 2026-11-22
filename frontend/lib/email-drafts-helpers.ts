import { ApiError } from "@/services/api-client";
import type { AttachmentRef, Draft, Issue, SendOutcome } from "@/types/email-drafts";

// ---------------------------------------------------------------- recipients
/** Splits "a@x.com, b@y.com; c@z.com" into trimmed non-empty entries. Validation stays with the server. */
export function splitRecipients(text: string): string[] {
  return text.split(/[,;\n]/).map((s) => s.trim()).filter(Boolean);
}
export function joinRecipients(list: { email: string }[]): string {
  return list.map((r) => r.email).join(", ");
}

// ---------------------------------------------------------------- attachments (mirrors the server allowlist)
export const ALLOWED_EXTENSIONS = ["pdf", "png", "jpg", "jpeg", "gif", "txt", "md", "csv", "json", "docx", "xlsx", "pptx", "ics", "log"] as const;
export const MAX_ATTACHMENTS = 5;
export const MAX_TOTAL_BYTES = 10 * 1024 * 1024;

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

/** Quick pre-check before uploading; the server remains the authority. Returns a message, or null when the file looks acceptable. */
export function checkAttachment(file: { name: string; size: number }, existing: Pick<AttachmentRef, "size">[]): string | null {
  const ext = file.name.includes(".") ? file.name.split(".").pop()!.toLowerCase() : "";
  if (!(ALLOWED_EXTENSIONS as readonly string[]).includes(ext))
    return `${file.name}: this file type is not allowed. Allowed: ${ALLOWED_EXTENSIONS.map((e) => `.${e}`).join(" ")}.`;
  if (file.size <= 0) return `${file.name} is empty.`;
  if (existing.length >= MAX_ATTACHMENTS) return `A draft can have at most ${MAX_ATTACHMENTS} attachments.`;
  const total = existing.reduce((sum, a) => sum + a.size, 0) + file.size;
  if (total > MAX_TOTAL_BYTES) return `Attachments can be at most 10 MB in total (this would make ${formatBytes(total)}).`;
  return null;
}

// ---------------------------------------------------------------- status badges (icon + text, never colour alone)
export type BadgeTone = "neutral" | "info" | "good" | "warn" | "bad";
export type BadgeIcon = "sparkles" | "pen" | "cloud" | "clock" | "send" | "check" | "alert" | "help" | "ban";
export interface BadgeSpec { key: string; label: string; tone: BadgeTone; icon: BadgeIcon; title?: string }

export function draftBadges(d: Pick<Draft, "status" | "origin" | "provider_saved" | "provider_stale" | "sent_at" | "provider_message_id" | "send_error">): BadgeSpec[] {
  const out: BadgeSpec[] = [];
  const ai = d.origin === "ai_generated" || d.origin === "ai_rewritten";
  out.push(ai ? { key: "origin", label: "AI-generated", tone: "info", icon: "sparkles", title: "Written by AI: review it before sending" }
              : { key: "origin", label: "Written by you", tone: "neutral", icon: "pen" });
  if (d.provider_saved) out.push({ key: "saved", label: d.provider_stale ? "Saved in your mailbox (out of date)" : "Saved in your mailbox", tone: d.provider_stale ? "warn" : "neutral", icon: "cloud",
    title: d.provider_stale ? "The copy in your mailbox is older than this draft" : "A copy is in your mailbox Drafts folder. Nothing was sent." });
  switch (d.status) {
    case "PENDING_REVIEW": case "APPROVED": out.push({ key: "status", label: "Waiting for confirmation", tone: "warn", icon: "clock" }); break;
    case "SENDING": out.push({ key: "status", label: "Sending", tone: "info", icon: "send" }); break;
    case "SENT": out.push({ key: "status", label: "Sent", tone: "good", icon: "check" }); break;
    case "FAILED": out.push({ key: "status", label: "Failed", tone: "bad", icon: "alert", title: d.send_error ?? undefined }); break;
    case "UNKNOWN": out.push({ key: "status", label: "Unknown outcome", tone: "warn", icon: "help", title: "It may have been sent" }); break;
    case "CANCELLED": out.push({ key: "status", label: "Cancelled", tone: "neutral", icon: "ban" }); break;
    default: break;
  }
  return out;
}

export const STATUS_FILTERS = [
  { value: "", label: "All drafts" }, { value: "GENERATED", label: "Drafts" }, { value: "PENDING_REVIEW", label: "Waiting for confirmation" },
  { value: "SENT", label: "Sent" }, { value: "FAILED", label: "Failed" }, { value: "UNKNOWN", label: "Unknown outcome" }, { value: "CANCELLED", label: "Cancelled" },
];

/** A draft in these states cannot be deleted (a send is or was in flight). */
export function canDelete(status: string): boolean {
  return !["SENDING", "SENT", "UNKNOWN"].includes(status);
}

export const blockingIssues = (issues: Issue[]) => issues.filter((i) => i.blocking);

// ---------------------------------------------------------------- send outcome
export interface OutcomeInfo { kind: SendOutcome; tone: BadgeTone; title: string; detail: string }

/** Wording for the server's confirm-send outcome. The server `message` is always appended; "sent" is only claimed for outcome `sent`. */
export function outcomeInfo(outcome: string, message: string): OutcomeInfo {
  switch (outcome) {
    case "sent": return { kind: "sent", tone: "good", title: "Sent", detail: message || "Your mail provider confirmed that the message was sent." };
    case "failed": return { kind: "failed", tone: "bad", title: "Not sent: the provider refused it",
      detail: `${message} Nothing was delivered. You can review the draft and try again.`.trim() };
    case "unknown": return { kind: "unknown", tone: "warn", title: "Outcome unknown: it MAY have been sent",
      detail: `${message} It was NOT retried automatically, to avoid sending it twice. Check your Sent mail before doing anything else.`.trim() };
    default: return { kind: "not_sent", tone: "bad", title: "Not sent", detail: message || "The message was not sent." };
  }
}

// ---------------------------------------------------------------- errors
export type ErrorKind = "reauth" | "not_connected" | "draft_state" | null;
export function errorKind(error: unknown): ErrorKind {
  if (!(error instanceof ApiError)) return null;
  if (error.code === "email_reauth_required") return "reauth";
  if (error.code === "provider_not_connected") return "not_connected";
  if (error.code === "email_draft_state") return "draft_state";
  return null;
}

// ---------------------------------------------------------------- time
export function formatCountdown(ms: number): string {
  if (ms <= 0) return "expired";
  const s = Math.floor(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
export function formatWhen(iso?: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** Value for an <input type="datetime-local"> (local time) to an ISO-8601 string with the local UTC offset. */
export function localToIso(value: string): string {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? "" : d.toISOString();
}
export function defaultReminderValue(now = new Date()): string {
  const d = new Date(now.getTime() + 24 * 3600 * 1000);
  d.setMinutes(0, 0, 0);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}
