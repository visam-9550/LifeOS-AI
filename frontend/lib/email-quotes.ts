import type { Evidence, Message } from "@/types/email";

const norm = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();

/**
 * The id of the thread message an evidence quote came from. The server's `message_id` wins when it names a message of this thread;
 * otherwise the quote is searched for (whitespace-insensitive) in the message bodies. Returns null when it cannot be tied to one message.
 */
export function messageForEvidence(evidence: Pick<Evidence, "quote" | "message_id">, messages: Pick<Message, "id" | "body_text">[]): string | null {
  if (evidence.message_id && messages.some((m) => m.id === evidence.message_id)) return evidence.message_id;
  const quote = norm(evidence.quote);
  if (!quote) return null;
  const hits = messages.filter((m) => norm(m.body_text).includes(quote));
  return hits.length === 1 ? hits[0].id : null;
}

/** DOM id used for a message card in the thread viewer, so quotes can scroll to it. */
export function messageDomId(messageId: string): string {
  return `mail-msg-${messageId.replace(/[^A-Za-z0-9_-]/g, "_")}`;
}
