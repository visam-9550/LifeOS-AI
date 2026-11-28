"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Check, Copy, Mail, RefreshCw, Send, Sparkles, Trash2, Wand2, X } from "lucide-react";
import { toast } from "sonner";
import { errorMessage, Spinner } from "@/components/finance/ui-states";
import { EmailPreview } from "@/components/email/mail-email-preview";
import { MailError } from "@/components/email/mail-error";
import { BOXED, Chip, ToneLength } from "@/components/email/mail-reply-options";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { generateReplyDraft } from "@/services/email";
import { deleteDraft, patchDraft, saveToProvider } from "@/services/email-drafts";
import type { ReplyLength, ReplyMode, ReplyTone } from "@/types/email";
import type { Draft } from "@/types/email-drafts";

const QUICK = [
  { label: "Accept", text: "Accept the request and confirm I will do it." },
  { label: "Decline politely", text: "Politely decline, thank them, and give a brief, kind reason." },
  { label: "Ask for details", text: "Ask for the missing details I need before I can answer." },
  { label: "Say thanks", text: "Thank them and acknowledge what they sent." },
  { label: "Confirm receipt", text: "Confirm that I received this and will get back to them soon." },
  { label: "Ask for an update", text: "Politely ask for an update on the status." },
];
const MODES: { id: ReplyMode; label: string; Icon: typeof Sparkles }[] = [{ id: "generate", label: "Generate with AI", Icon: Sparkles }, { id: "improve", label: "Improve my reply", Icon: Wand2 }];

/**
 * Reply with AI, inline under the conversation. Two ways in: let the AI write a reply, or write your own and let the AI polish it without changing what you meant.
 * The result is a complete email (greeting, short paragraphs, closing, sign-off) you can preview, edit, copy, regenerate in another tone or length, save as a Gmail draft,
 * or send. Nothing is sent from here: "Review & send" opens the draft, where sending needs its own confirmation of the exact content.
 */
export function MailAiReply({ threadId, accountId, onClose }: { threadId: string; accountId?: string; onClose: () => void }) {
  const router = useRouter();
  const [mode, setMode] = useState<ReplyMode>("generate");
  const [instruction, setInstruction] = useState("");
  const [mine, setMine] = useState("");
  const [tone, setTone] = useState<ReplyTone>("professional");
  const [customTone, setCustomTone] = useState<string | null>(null);
  const [length, setLength] = useState<ReplyLength>("medium");
  const [replyAll, setReplyAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [view, setView] = useState<"preview" | "edit">("preview");
  const [saving, setSaving] = useState<"gmail" | "review" | null>(null);
  const [savedToGmail, setSavedToGmail] = useState(false);

  const canWrite = mode === "improve" ? mine.trim().length > 0 : true;
  const changed = !!draft && (body !== draft.body || subject !== draft.subject);

  async function write() {
    setBusy(true);
    setError(null);
    try {
      const next = await generateReplyDraft({
        thread_id: threadId, mode, instruction, user_content: mode === "improve" ? mine : undefined, tone, custom_tone: customTone?.trim() || undefined, length, reply_all: replyAll, account_id: accountId,
      });
      if (draft) void deleteDraft(draft.id).catch(() => undefined); // a rewritten reply replaces the previous unsent draft
      setDraft(next);
      setSubject(next.subject);
      setBody(next.body);
      setSavedToGmail(false);
      setView("preview");
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  async function persist(): Promise<Draft | null> {
    if (!draft) return null;
    if (!changed) return draft;
    const next = await patchDraft(draft.id, { body, subject });
    setDraft(next);
    setSubject(next.subject);
    setBody(next.body);
    return next;
  }

  async function saveGmail() {
    setSaving("gmail");
    setError(null);
    try {
      const d = await persist();
      if (d) await saveToProvider(d.id);
      setSavedToGmail(true);
      toast.success("Saved to your Gmail drafts. Nothing was sent.");
    } catch (e) {
      setError(e);
    } finally {
      setSaving(null);
    }
  }

  async function review() {
    setSaving("review");
    try {
      const d = await persist();
      if (d) router.push(`/email?tab=drafts&draft=${encodeURIComponent(d.id)}`);
    } catch (e) {
      setError(e);
      setSaving(null);
    }
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(`${subject ? `Subject: ${subject}\n\n` : ""}${body}`);
      toast.success("Copied.");
    } catch {
      toast.error("Could not copy. Select the text and copy it yourself.");
    }
  }

  async function discard() {
    if (draft) await deleteDraft(draft.id).catch((e) => toast.error(errorMessage(e)));
    onClose();
  }

  return (
    <section aria-label="Reply with AI" className="space-y-4 rounded-2xl border bg-card p-4 shadow-sm">
      <header className="flex items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold"><Sparkles className="size-4 text-gold-ink" aria-hidden />Reply with AI</h3>
        <Button type="button" variant="ghost" size="icon-sm" aria-label="Close reply" onClick={() => { if (draft) void discard(); else onClose(); }}><X /></Button>
      </header>

      <div role="tablist" aria-label="How to write the reply" className="flex gap-1 rounded-xl bg-muted p-1">
        {MODES.map(({ id, label, Icon }) => (
          <button key={id} type="button" role="tab" aria-selected={mode === id} onClick={() => setMode(id)}
                  className={cn("flex flex-1 items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring", mode === id ? "bg-card font-medium shadow-sm" : "text-muted-foreground hover:text-foreground")}>
            <Icon className="size-4" aria-hidden />{label}
          </button>
        ))}
      </div>

      {mode === "generate" ? (
        <div className="space-y-2">
          <p className="text-xs font-medium text-muted-foreground">What should the reply do? (or let the AI decide)</p>
          <div className="flex flex-wrap gap-1.5">{QUICK.map((q) => <Chip key={q.label} active={instruction === q.text} onClick={() => setInstruction(instruction === q.text ? "" : q.text)}>{q.label}</Chip>)}</div>
          <label htmlFor="ai-reply-instruction" className="sr-only">Instruction for the reply (optional)</label>
          <Textarea id="ai-reply-instruction" className={BOXED} value={instruction} onChange={(e) => setInstruction(e.target.value)} maxLength={2000} rows={2}
                    placeholder="Optional: tell the AI what to say, e.g. “Say I can meet Thursday after 3pm.”" />
        </div>
      ) : (
        <div className="space-y-2">
          <label htmlFor="ai-reply-mine" className="text-xs font-medium text-muted-foreground">Write your reply. The AI will polish it and keep your meaning, dates and commitments.</label>
          <Textarea id="ai-reply-mine" className={BOXED} value={mine} onChange={(e) => setMine(e.target.value)} maxLength={8000} rows={4} placeholder="e.g. The project is almost completed. I will share it tomorrow." />
          <label htmlFor="ai-reply-extra" className="sr-only">Extra instructions (optional)</label>
          <Input id="ai-reply-extra" value={instruction} onChange={(e) => setInstruction(e.target.value)} maxLength={500} placeholder="Optional: e.g. make it suitable for a client" />
        </div>
      )}

      <ToneLength tone={tone} onTone={setTone} customTone={customTone} onCustomTone={setCustomTone} length={length} onLength={setLength} />
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={replyAll} onChange={(e) => setReplyAll(e.target.checked)} />Reply to everyone on the conversation</label>

      <div className="flex flex-wrap items-center justify-end gap-3">
        <span aria-live="polite">{busy && <Spinner label={mode === "improve" ? "Improving your reply" : "Writing your reply"} />}</span>
        <Button type="button" disabled={busy || !canWrite} onClick={write}>
          {draft ? <><RefreshCw />Regenerate</> : mode === "improve" ? <><Wand2 />Improve my reply</> : <><Sparkles />{instruction.trim() ? "Write reply" : "Write reply for me"}</>}
        </Button>
      </div>

      {!!error && <MailError error={error} />}

      {draft && (
        <div className="space-y-3 border-t pt-4" aria-live="polite">
          <dl className="grid grid-cols-[3.5rem_1fr] items-center gap-x-2 gap-y-1.5 text-sm">
            <dt className="text-muted-foreground">To</dt><dd className="break-all">{draft.to.map((r) => (r.name ? `${r.name} <${r.email}>` : r.email)).join(", ") || "(none)"}</dd>
            {draft.cc.length > 0 && <><dt className="text-muted-foreground">Cc</dt><dd className="break-all">{draft.cc.map((r) => r.email).join(", ")}</dd></>}
            <dt className="text-muted-foreground"><label htmlFor="ai-reply-subject">Subject</label></dt>
            <dd><Input id="ai-reply-subject" value={subject} maxLength={300} onChange={(e) => setSubject(e.target.value)} className="h-8" /></dd>
          </dl>
          <div role="tablist" aria-label="Reply view" className="flex gap-1 border-b">
            {(["preview", "edit"] as const).map((v) => (
              <button key={v} type="button" role="tab" aria-selected={view === v} onClick={() => setView(v)}
                      className={cn("-mb-px border-b-2 px-3 py-1.5 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring", view === v ? "border-primary font-medium" : "border-transparent text-muted-foreground hover:text-foreground")}>
                {v === "preview" ? "Preview" : "Edit"}
              </button>
            ))}
          </div>
          {view === "preview"
            ? <div className="rounded-xl border bg-background p-4"><EmailPreview text={body} structure={changed ? null : draft.structure} /></div>
            : <div><label htmlFor="ai-reply-body" className="sr-only">Reply text</label><Textarea id="ai-reply-body" value={body} onChange={(e) => setBody(e.target.value)} maxLength={20000} className={cn(BOXED, "font-sans text-sm leading-relaxed")} rows={Math.min(20, Math.max(9, body.split("\n").length + 1))} /></div>}
          {draft.warnings.length > 0 && <div role="note" className="rounded-lg bg-amber-500/10 p-3 text-xs">{draft.warnings.map((w) => <p key={w}>{w}</p>)}</div>}
          {draft.open_questions.length > 0 && (
            <div role="note" className="rounded-lg bg-amber-500/10 p-3 text-xs">
              <p className="font-medium">The AI needs you to check:</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-4">{draft.open_questions.map((q) => <li key={q}>{q}</li>)}</ul>
            </div>
          )}
          <p className="text-xs text-muted-foreground">Nothing has been sent. {changed ? "You have unsaved edits. " : ""}Change the tone or length above and press Regenerate to write it again.</p>
          <div className="flex flex-wrap items-center justify-end gap-2">
            <span aria-live="polite">{saving && <Spinner label={saving === "gmail" ? "Saving to Gmail" : "Saving"} />}</span>
            <Button type="button" variant="ghost" size="sm" disabled={busy || saving !== null} onClick={discard}><Trash2 />Discard</Button>
            <Button type="button" variant="outline" size="sm" onClick={copy}><Copy />Copy</Button>
            <Button type="button" variant="outline" size="sm" disabled={busy || saving !== null || !body.trim()} onClick={saveGmail}>{savedToGmail ? <Check /> : <Mail />}{savedToGmail ? "Saved to Gmail drafts" : "Save as Gmail draft"}</Button>
            <Button type="button" size="sm" disabled={busy || saving !== null || !body.trim()} onClick={review}>{changed ? <Check /> : <Send />}{changed ? "Save & review to send" : "Review & send"}</Button>
          </div>
        </div>
      )}
    </section>
  );
}
