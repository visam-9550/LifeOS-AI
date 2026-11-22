"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Sparkles } from "lucide-react";
import { toast } from "sonner";
import { SelectField } from "@/components/finance/fields";
import { Field } from "@/components/finance/fields";
import { Spinner } from "@/components/finance/ui-states";
import { MailError } from "@/components/email/mail-error";
import { Button } from "@/components/ui/button";
import { DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { generateReplyDraft } from "@/services/email";
import type { ReplyLength, ReplyTone } from "@/types/email";

const TONES: ReplyTone[] = ["professional", "formal", "friendly", "concise", "persuasive", "polite", "technical"];
const LENGTHS: ReplyLength[] = ["short", "medium", "long"];
const cap = (s: string) => s[0].toUpperCase() + s.slice(1);

/** Asks the AI for a reply DRAFT. Nothing is sent: the draft opens in the Drafts tab for review. */
export function MailReplyDialogContent({ threadId, accountId }: { threadId: string; accountId?: string }) {
  const router = useRouter();
  const [instruction, setInstruction] = useState("");
  const [tone, setTone] = useState<ReplyTone>("professional");
  const [length, setLength] = useState<ReplyLength>("medium");
  const [replyAll, setReplyAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!instruction.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const draft = await generateReplyDraft({ thread_id: threadId, instruction: instruction.trim(), tone, length, reply_all: replyAll, account_id: accountId });
      toast.success("Draft created. Review it before anything is sent.");
      router.push(`/email?tab=drafts&draft=${encodeURIComponent(draft.id)}`);
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <DialogContent>
      <form onSubmit={submit} className="grid gap-4">
        <DialogHeader>
          <DialogTitle>Reply with AI</DialogTitle>
          <DialogDescription>The AI writes a draft from your instruction and this conversation. Nothing is sent: you review and edit the draft first, and sending needs a separate confirmation.</DialogDescription>
        </DialogHeader>
        <Field id="reply-instruction" label="What should the reply say?">
          <Textarea id="reply-instruction" value={instruction} onChange={(e) => setInstruction(e.target.value)} maxLength={2000} rows={4} required />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <SelectField id="reply-tone" label="Tone" value={tone} onChange={(e) => setTone(e.target.value as ReplyTone)} options={TONES.map((t) => ({ value: t, label: cap(t) }))} />
          <SelectField id="reply-length" label="Length" value={length} onChange={(e) => setLength(e.target.value as ReplyLength)} options={LENGTHS.map((t) => ({ value: t, label: cap(t) }))} />
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={replyAll} onChange={(e) => setReplyAll(e.target.checked)} />Reply to everyone on the conversation</label>
        {!!error && <MailError error={error} />}
        <DialogFooter>
          <span aria-live="polite">{busy && <Spinner label="Writing a draft" />}</span>
          <Button type="submit" disabled={busy || !instruction.trim()}><Sparkles />Create draft</Button>
        </DialogFooter>
      </form>
    </DialogContent>
  );
}
