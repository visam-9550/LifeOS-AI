"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Bell, Info } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { ErrorNotice, TONES } from "@/components/email/drafts-shared";
import { Field, SelectField, TextField } from "@/components/finance/fields";
import { Spinner } from "@/components/finance/ui-states";
import { defaultReminderValue, localToIso } from "@/lib/email-drafts-helpers";
import { generateDraft, remindFollowUp } from "@/services/email-drafts";
import type { FollowUpItem, Remind, Tone } from "@/types/email-drafts";

export function RemindDialog({ item, onClose, onDone }: { item: FollowUpItem; onClose: () => void; onDone: () => void }) {
  const [when, setWhen] = useState(() => defaultReminderValue());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [result, setResult] = useState<Remind | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    const iso = localToIso(when);
    if (!iso) return setProblem("Choose a date and time.");
    if (new Date(iso).getTime() <= Date.now()) return setProblem("Choose a time in the future.");
    setProblem(null);
    setBusy(true);
    try {
      const res = await remindFollowUp({ thread_id: item.thread_id, remind_at: iso });
      setResult(res);
      if (!res.already_existed) toast.success("Reminder set.");
      onDone();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open onOpenChange={(v) => !v && !busy && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Remind me about this conversation</DialogTitle>
          <DialogDescription>{item.subject || "(no subject)"}. Only one reminder is kept per conversation.</DialogDescription>
        </DialogHeader>
        {result ? (
          <div role="status" className="space-y-3">
            <p className="flex gap-2 rounded-lg border p-3 text-sm"><Info className="mt-0.5 size-4 shrink-0" aria-hidden />
              <span>{result.already_existed ? "A reminder already exists for this conversation, so no new one was created. " : "Your reminder was created. "}{result.note}</span></p>
            <DialogFooter><Button type="button" onClick={onClose}>Close</Button></DialogFooter>
          </div>
        ) : (
          <form onSubmit={submit} className="grid gap-3" noValidate>
            <TextField id="rm-when" label="Remind me at" type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} error={problem ?? undefined} />
            {error != null && <ErrorNotice error={error} />}
            <DialogFooter className="items-center">
              {busy && <Spinner label="Setting the reminder…" />}
              <Button type="button" variant="outline" disabled={busy} onClick={onClose}>Cancel</Button>
              <Button type="submit" disabled={busy}><Bell />Set reminder</Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}

export function FollowUpDraftDialog({ item, onClose }: { item: FollowUpItem; onClose: () => void }) {
  const router = useRouter();
  const kind = item.direction === "you_owe" ? "reply" : "followup";
  const [instruction, setInstruction] = useState("");
  const [tone, setTone] = useState<Tone>("polite");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [problem, setProblem] = useState<string | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!instruction.trim()) return setProblem("Say briefly what the email should do.");
    setProblem(null);
    setError(null);
    setBusy(true);
    try {
      const draft = await generateDraft({ kind, instruction: instruction.trim(), tone, length: "short", thread_id: item.thread_id });
      toast.success("Draft written. Review it before sending.");
      router.push(`/email?tab=drafts&draft=${encodeURIComponent(draft.id)}`);
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  }

  return (
    <Dialog open onOpenChange={(v) => !v && !busy && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{kind === "reply" ? "Draft a reply" : "Draft a follow-up"}</DialogTitle>
          <DialogDescription>{item.subject || "(no subject)"}. The draft is only saved for review: nothing is sent.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="grid gap-3" noValidate>
          <Field id="fu-instruction" label="What should it say?" error={problem ?? undefined}>
            <Textarea id="fu-instruction" rows={3} maxLength={2000} value={instruction} onChange={(e) => setInstruction(e.target.value)} placeholder="e.g. Politely ask for an update by Friday" />
          </Field>
          <SelectField id="fu-tone" label="Tone" value={tone} onChange={(e) => setTone(e.target.value as Tone)} options={TONES} />
          {error != null && <ErrorNotice error={error} />}
          <DialogFooter className="items-center">
            {busy && <Spinner label="Writing the draft…" />}
            <Button type="button" variant="outline" disabled={busy} onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={busy}>Write draft</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
