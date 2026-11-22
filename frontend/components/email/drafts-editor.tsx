"use client";

import { useState } from "react";
import { AlertTriangle, Cloud, HelpCircle, Info, RotateCcw, Save, Send, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { AttachmentsPanel, RewriteTools, SubjectIdeas } from "@/components/email/drafts-editor-tools";
import { DraftBadges, ErrorNotice } from "@/components/email/drafts-shared";
import { SendDialog } from "@/components/email/drafts-send-dialog";
import { Field, SelectField, TextField } from "@/components/finance/fields";
import { ErrorState, LoadingBlock, Spinner } from "@/components/finance/ui-states";
import { useAsync } from "@/hooks/use-async";
import { blockingIssues, canDelete, formatWhen, joinRecipients, splitRecipients } from "@/lib/email-drafts-helpers";
import { deleteDraft, getDraft, listMailAccounts, patchDraft, saveToProvider } from "@/services/email-drafts";
import { errorKind } from "@/lib/email-drafts-helpers";
import type { Draft } from "@/types/email-drafts";

interface Props { draft: Draft; onChanged: (draft: Draft) => void; onDeleted: (id: string) => void; onStale: () => void }

function DraftForm({ draft, onChanged, onDeleted, onStale }: Props) {
  const [to, setTo] = useState(joinRecipients(draft.to));
  const [cc, setCc] = useState(joinRecipients(draft.cc));
  const [bcc, setBcc] = useState(joinRecipients(draft.bcc));
  const [subject, setSubject] = useState(draft.subject);
  const [body, setBody] = useState(draft.body);
  const [accountId, setAccountId] = useState(draft.account_id ?? "");
  const [busy, setBusy] = useState<null | "save" | "provider" | "delete" | "restore">(null);
  const [error, setError] = useState<unknown>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [sending, setSending] = useState(false);
  const [seen, setSeen] = useState(draft);

  // A newer server copy arrived (rewrite, attachment, restore...): take its values for every field the user has not edited.
  if (seen !== draft) {
    const keep = <T,>(local: T, was: T, next: T) => (local === was ? next : local);
    setSeen(draft);
    setTo((v) => keep(v, joinRecipients(seen.to), joinRecipients(draft.to)));
    setCc((v) => keep(v, joinRecipients(seen.cc), joinRecipients(draft.cc)));
    setBcc((v) => keep(v, joinRecipients(seen.bcc), joinRecipients(draft.bcc)));
    setSubject((v) => keep(v, seen.subject, draft.subject));
    setBody((v) => keep(v, seen.body, draft.body));
  }

  const accounts = useAsync((signal) => listMailAccounts(signal), [draft.account_id ? "has" : "none"]);
  const usable = (accounts.data?.items ?? []).filter((a) => a.status === "active" && a.access === "read_write");

  const editable = draft.editable;
  const dirty = to !== joinRecipients(draft.to) || cc !== joinRecipients(draft.cc) || bcc !== joinRecipients(draft.bcc) || subject !== draft.subject || body !== draft.body
    || (!draft.account_id && accountId !== "");
  const blockers = blockingIssues(draft.issues);
  const terminal = ["SENDING", "SENT", "UNKNOWN"].includes(draft.status);

  function fail(e: unknown) {
    setError(e);
    if (errorKind(e) === "draft_state") onStale();
  }

  async function save(): Promise<Draft> {
    if (!dirty) return draft;
    const saved = await patchDraft(draft.id, {
      to: splitRecipients(to), cc: splitRecipients(cc), bcc: splitRecipients(bcc), subject, body, ...(!draft.account_id && accountId ? { account_id: accountId } : {}),
    });
    onChanged(saved);
    return saved;
  }

  async function run<T>(kind: NonNullable<typeof busy>, fn: () => Promise<T>, done?: (v: T) => void) {
    setBusy(kind);
    setError(null);
    try {
      done?.(await fn());
    } catch (e) {
      fail(e);
    } finally {
      setBusy(null);
    }
  }

  const off = !editable || busy !== null;
  return (
    <div className="space-y-5">
      <header className="space-y-2">
        <DraftBadges draft={draft} />
        {draft.status === "SENT" && (
          <p role="status" className="text-sm font-medium text-green-800 dark:text-green-300">
            Sent {formatWhen(draft.sent_at)}{draft.provider_message_id ? <> · provider message id <code>{draft.provider_message_id}</code></> : null}
          </p>
        )}
        {draft.status === "FAILED" && <p role="status" className="text-sm text-destructive">The provider refused this message{draft.send_error ? `: ${draft.send_error}` : "."} Nothing was delivered. Review the draft and try again.</p>}
        {draft.status === "UNKNOWN" && (
          <p role="status" className="flex items-start gap-2 text-sm">
            <HelpCircle className="mt-0.5 size-4 shrink-0" aria-hidden />
            <span>The outcome of this send is unknown: it may have been sent and it was not retried. {draft.send_error}</span>
          </p>
        )}
        {draft.status === "UNKNOWN" && <Button type="button" size="sm" onClick={() => setSending(true)}>Resolve: check my Sent mail</Button>}
        {!editable && <p className="flex items-center gap-2 text-sm text-muted-foreground"><Info className="size-4" aria-hidden />This draft can no longer be edited.</p>}
      </header>

      {blockers.length > 0 && (
        <div role="alert" className="space-y-2 rounded-lg border border-destructive/50 bg-destructive/5 p-3 text-sm">
          <p className="font-medium">This draft cannot be sent yet:</p>
          <ul className="space-y-1">{blockers.map((i) => <li key={i.code} className="flex gap-2"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />{i.message}</li>)}</ul>
        </div>
      )}
      {draft.issues.filter((i) => !i.blocking).length > 0 && (
        <ul aria-label="Notes" className="space-y-1 text-sm">{draft.issues.filter((i) => !i.blocking).map((i) => <li key={i.code} className="flex gap-2"><Info className="mt-0.5 size-4 shrink-0" aria-hidden />{i.message}</li>)}</ul>
      )}
      {draft.warnings.length > 0 && (
        <ul aria-label="Warnings" className="space-y-1 rounded-lg border border-amber-500/50 p-3 text-sm">{draft.warnings.map((w) => <li key={w} className="flex gap-2"><AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />{w}</li>)}</ul>
      )}
      {draft.open_questions.length > 0 && (
        <div className="rounded-lg border p-3 text-sm"><p className="font-medium">Questions for you to settle</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">{draft.open_questions.map((q) => <li key={q}>{q}</li>)}</ul></div>
      )}

      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); void run("save", save, () => toast.success("Draft saved.")); }}>
        <TextField id="dr-to" label="To" value={to} disabled={off} onChange={(e) => setTo(e.target.value)} hint="Separate several addresses with commas. The server checks every address." />
        <div className="grid gap-3 sm:grid-cols-2">
          <TextField id="dr-cc" label="Cc" value={cc} disabled={off} onChange={(e) => setCc(e.target.value)} />
          <TextField id="dr-bcc" label="Bcc" value={bcc} disabled={off} onChange={(e) => setBcc(e.target.value)} />
        </div>
        {!draft.account_id && (
          <SelectField id="dr-account" label="Send from" value={accountId} disabled={off} onChange={(e) => setAccountId(e.target.value)}
                       options={[{ value: "", label: usable.length ? "Choose an account…" : "No account that can send is connected" }, ...usable.map((a) => ({ value: a.id, label: a.email }))]} />
        )}
        {draft.account && <p className="text-sm text-muted-foreground">Sending from <span className="font-medium text-foreground">{draft.account}</span></p>}
        <TextField id="dr-subject" label="Subject" value={subject} maxLength={300} disabled={off} onChange={(e) => setSubject(e.target.value)} />
        <Field id="dr-body" label="Message"><Textarea id="dr-body" rows={12} value={body} disabled={off} onChange={(e) => setBody(e.target.value)} className="font-sans" /></Field>
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" disabled={off || !dirty}><Save />Save changes</Button>
          {draft.can_restore_previous && (
            <Button type="button" variant="outline" disabled={off} onClick={() => void run("restore", () => patchDraft(draft.id, { restore_previous: true }), (d) => { setTo(joinRecipients(d.to)); setCc(joinRecipients(d.cc)); setBcc(joinRecipients(d.bcc)); setSubject(d.subject); setBody(d.body); onChanged(d); toast("Previous version restored."); })}>
              <RotateCcw />Restore previous version
            </Button>
          )}
          {dirty && <span className="text-xs text-muted-foreground">Unsaved changes</span>}
          {busy === "save" && <Spinner label="Saving…" />}
          {busy === "restore" && <Spinner label="Restoring…" />}
        </div>
      </form>

      {editable && <SubjectIdeas draft={draft} disabled={off} onApply={setSubject} />}
      {editable && <RewriteTools draft={draft} disabled={off} ensureSaved={save} onDraft={onChanged} />}
      <AttachmentsPanel draft={draft} disabled={off} onDraft={onChanged} />

      {error != null && <ErrorNotice error={error} />}

      <div className="flex flex-wrap items-center gap-2 border-t pt-4">
        <Button type="button" disabled={busy !== null || blockers.length > 0 || terminal || draft.status === "CANCELLED"}
                onClick={() => void run("save", save, () => setSending(true))}>
          <Send />Review and send
        </Button>
        <Button type="button" variant="outline" disabled={off || !draft.account_id}
                onClick={() => void run("provider", async () => { await save(); return saveToProvider(draft.id); }, (d) => { onChanged(d); toast.success("Saved to your mailbox drafts. Nothing was sent."); })}>
          <Cloud />Save to my mailbox drafts
        </Button>
        <Button type="button" variant="ghost" className="text-destructive" disabled={busy !== null || !canDelete(draft.status)} onClick={() => setConfirmDelete(true)}><Trash2 />Delete</Button>
        {busy === "provider" && <Spinner label="Saving to your mailbox…" />}
      </div>
      <p className="text-xs text-muted-foreground">
        Saving to your mailbox keeps a copy in your provider Drafts folder and sends nothing. {blockers.length > 0 ? "Review and send is disabled until the problems above are fixed. " : ""}
        {!draft.account_id ? "Choose an account to send from, save, then save it to your mailbox. " : ""}
        {canDelete(draft.status) ? "" : "A draft that is sending, sent or has an unknown outcome cannot be deleted."}
      </p>

      <Dialog open={confirmDelete} onOpenChange={(v) => busy !== "delete" && setConfirmDelete(v)}>
        <DialogContent>
          <DialogHeader><DialogTitle>Delete this draft?</DialogTitle><DialogDescription>The draft is removed from LifeOS. A copy saved in your mailbox is not touched.</DialogDescription></DialogHeader>
          <DialogFooter className="items-center">
            {busy === "delete" && <Spinner label="Deleting…" />}
            <Button type="button" variant="outline" disabled={busy === "delete"} onClick={() => setConfirmDelete(false)}>Keep it</Button>
            <Button type="button" variant="destructive" disabled={busy === "delete"}
                    onClick={() => void run("delete", () => deleteDraft(draft.id), () => { setConfirmDelete(false); toast("Draft deleted."); onDeleted(draft.id); })}>Delete draft</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {sending && (
        <SendDialog draftId={draft.id} initialDraft={draft.status === "UNKNOWN" ? draft : undefined}
                    onClose={(d) => { setSending(false); if (d) onChanged(d); else onStale(); }} />
      )}
    </div>
  );
}

/** Loads one draft and keeps the latest server copy; the form is re-created whenever the server returns a new version. */
export function DraftEditor({ draftId, onChanged, onDeleted }: { draftId: string; onChanged: (draft: Draft) => void; onDeleted: (id: string) => void }) {
  const load = useAsync((signal) => getDraft(draftId, signal), [draftId]);
  const [override, setOverride] = useState<Draft | null>(null);
  const draft = override && override.id === draftId ? override : load.data && load.data.id === draftId ? load.data : null;

  if (!draft) return load.error ? <ErrorState error={load.error} onRetry={load.reload} /> : <LoadingBlock label="Loading the draft" lines={4} />;
  return (
    <DraftForm key={draft.id} draft={draft}
               onChanged={(d) => { setOverride(d); onChanged(d); }} onDeleted={onDeleted} onStale={() => { setOverride(null); load.reload(); }} />
  );
}
