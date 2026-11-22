"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { ErrorNotice, LENGTHS, TONES } from "@/components/email/drafts-shared";
import { Field, SelectField, TextField } from "@/components/finance/fields";
import { Spinner } from "@/components/finance/ui-states";
import { splitRecipients } from "@/lib/email-drafts-helpers";
import { createDraft, generateDraft } from "@/services/email-drafts";
import type { Draft, DraftKind, Length, Tone } from "@/types/email-drafts";

const KINDS = [{ value: "new", label: "New email" }, { value: "reply", label: "Reply to a conversation" }, { value: "followup", label: "Follow-up on a conversation" }];

export function NewDraftDialog({ open, onOpenChange, onCreated }: { open: boolean; onOpenChange: (open: boolean) => void; onCreated: (draft: Draft) => void }) {
  const [mode, setMode] = useState<"manual" | "ai">("manual");
  const [kind, setKind] = useState<DraftKind>("new");
  const [instruction, setInstruction] = useState("");
  const [tone, setTone] = useState<Tone>("professional");
  const [length, setLength] = useState<Length>("medium");
  const [to, setTo] = useState("");
  const [threadId, setThreadId] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [problem, setProblem] = useState<string | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    setProblem(null);
    if (mode === "ai") {
      if (!instruction.trim()) return setProblem("Tell the assistant what the email should say.");
      if (kind === "new" && !splitRecipients(to).length) return setProblem("Enter at least one recipient. Recipients are never invented for a new email.");
      if (kind !== "new" && !threadId.trim()) return setProblem("Enter the conversation (thread) id. You can open it from the Mail tab.");
    }
    setBusy(true);
    try {
      const draft = mode === "ai"
        ? await generateDraft({ kind, instruction: instruction.trim(), tone, length, ...(kind === "new" ? { to: splitRecipients(to) } : { thread_id: threadId.trim() }) })
        : await createDraft({ to: splitRecipients(to), subject, body, ...(threadId.trim() ? { thread_id: threadId.trim() } : {}) });
      toast.success(mode === "ai" ? "Draft written. Review it before sending." : "Draft created.");
      onCreated(draft);
      onOpenChange(false);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={(v) => !busy && onOpenChange(v)}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>New draft</DialogTitle>
          <DialogDescription>A draft is never sent until you review and confirm the exact content.</DialogDescription>
        </DialogHeader>
        <div role="group" aria-label="How to start" className="flex gap-2">
          <Button type="button" size="sm" variant={mode === "manual" ? "default" : "outline"} aria-pressed={mode === "manual"} onClick={() => setMode("manual")}>Write it myself</Button>
          <Button type="button" size="sm" variant={mode === "ai" ? "default" : "outline"} aria-pressed={mode === "ai"} onClick={() => setMode("ai")}>Have AI write it</Button>
        </div>
        <form onSubmit={submit} className="grid gap-3" noValidate>
          {mode === "ai" && (
            <>
              <SelectField id="nd-kind" label="Kind" value={kind} onChange={(e) => setKind(e.target.value as DraftKind)} options={KINDS} />
              <Field id="nd-instruction" label="What should the email say?">
                <Textarea id="nd-instruction" rows={3} maxLength={2000} value={instruction} onChange={(e) => setInstruction(e.target.value)} placeholder="e.g. Ask whether the invoice was received" />
              </Field>
              <div className="grid gap-3 sm:grid-cols-2">
                <SelectField id="nd-tone" label="Tone" value={tone} onChange={(e) => setTone(e.target.value as Tone)} options={TONES} />
                <SelectField id="nd-length" label="Length" value={length} onChange={(e) => setLength(e.target.value as Length)} options={LENGTHS} />
              </div>
            </>
          )}
          {(mode === "manual" || kind === "new") && (
            <TextField id="nd-to" label="To" value={to} onChange={(e) => setTo(e.target.value)} placeholder="name@example.com, other@example.com"
                       hint={mode === "ai" ? "You must give the recipients: they are never invented." : "Separate several addresses with commas. The server checks them."} />
          )}
          {(mode === "ai" ? kind !== "new" : true) && (
            <TextField id="nd-thread" label={mode === "ai" ? "Conversation (thread) id" : "Reply inside a conversation (optional thread id)"} value={threadId} onChange={(e) => setThreadId(e.target.value)}
                       hint={mode === "ai" ? "Recipients and subject are taken from that conversation." : undefined} />
          )}
          {mode === "manual" && (
            <>
              <TextField id="nd-subject" label="Subject" value={subject} maxLength={300} onChange={(e) => setSubject(e.target.value)} />
              <Field id="nd-body" label="Message"><Textarea id="nd-body" rows={6} value={body} onChange={(e) => setBody(e.target.value)} /></Field>
            </>
          )}
          {problem && <p role="alert" className="text-sm text-destructive">{problem}</p>}
          {error != null && <ErrorNotice error={error} />}
          <DialogFooter className="items-center">
            {busy && <Spinner label={mode === "ai" ? "Writing the draft…" : "Creating…"} />}
            <Button type="button" variant="outline" disabled={busy} onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" disabled={busy}>{mode === "ai" ? "Write draft" : "Create draft"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
