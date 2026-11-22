"use client";

import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Check, CircleHelp, Info } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ErrorNotice, TONE_CLASS } from "@/components/email/drafts-shared";
import { Spinner } from "@/components/finance/ui-states";
import { blockingIssues, formatBytes, formatCountdown, formatWhen, outcomeInfo } from "@/lib/email-drafts-helpers";
import { ApiError } from "@/services/api-client";
import { cancelSend, confirmSend, getPreview, markUnsent, reconcileDraft, requestSend } from "@/services/email-drafts";
import type { ConfirmSend, Draft, Preview, SendRequest } from "@/types/email-drafts";
import { cn } from "@/lib/utils";

type Phase = "loading" | "review" | "sending" | "result" | "error";

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="grid gap-0.5 sm:grid-cols-[5rem_1fr] sm:gap-3"><dt className="text-xs font-medium text-muted-foreground sm:pt-0.5">{label}</dt><dd className="min-w-0 break-words text-sm">{children}</dd></div>;
}

/**
 * The two-step send. Opening this only asks the server for a confirmation (nothing is sent). "Confirm and send" is the one action that sends,
 * and the result is shown exactly as the server reports it: never an optimistic "sent", never an automatic retry.
 */
export function SendDialog({ draftId, initialDraft, onClose }: { draftId: string; initialDraft?: Draft; onClose: (draft?: Draft) => void }) {
  const [phase, setPhase] = useState<Phase>(initialDraft ? "result" : "loading");
  const [request, setRequest] = useState<SendRequest | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [result, setResult] = useState<ConfirmSend | null>(null);
  const [current, setCurrent] = useState<Draft | null>(initialDraft ?? null);
  const [error, setError] = useState<unknown>(null);
  const [now, setNow] = useState(() => Date.now());
  const [busy, setBusy] = useState<null | "reconcile" | "unsent">(null);
  const [confirmUnsent, setConfirmUnsent] = useState(false);
  const [reconcileNote, setReconcileNote] = useState<string | null>(null);
  const [expiredByServer, setExpiredByServer] = useState(false);
  const started = useRef(false);

  async function start() {
    setPhase("loading");
    setError(null);
    setExpiredByServer(false);
    try {
      const req = await requestSend(draftId);
      const prev = await getPreview(draftId);
      setRequest(req);
      setPreview(prev);
      setCurrent(req.draft);
      setNow(Date.now());
      setPhase("review");
    } catch (e) {
      setError(e);
      setPhase("error");
    }
  }

  useEffect(() => {
    if (started.current || initialDraft) return;
    started.current = true;
    void start();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (phase !== "review") return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [phase]);

  const expiresAt = request?.execution.confirmation_expires_at ? new Date(request.execution.confirmation_expires_at).getTime() : null;
  const remaining = expiresAt === null ? null : expiresAt - now;
  const expired = expiredByServer || (remaining !== null && remaining <= 0);
  const planHash = request?.plan_hash ?? request?.execution.plan_hash ?? null;

  async function confirm() {
    if (!request || !planHash) return;
    setPhase("sending");
    setError(null);
    try {
      const res = await confirmSend(draftId, request.execution.id, planHash);
      setResult(res);
      setCurrent(res.draft);
      setPhase("result");
      if (res.outcome === "sent") toast.success("Sent. Your mail provider confirmed it.");
    } catch (e) {
      if (e instanceof ApiError && e.code === "confirmation_expired") setExpiredByServer(true);
      setError(e);
      setPhase("review");
    }
  }

  async function cancel() {
    // Cancelling is best effort: the confirmation also expires on its own.
    try { if (phase === "review") { const d = await cancelSend(draftId); toast("Review cancelled. Nothing was sent."); onClose(d); return; } } catch { /* ignore */ }
    onClose(current ?? undefined);
  }

  async function reconcile() {
    setBusy("reconcile");
    setError(null);
    try {
      const res = await reconcileDraft(draftId);
      setCurrent(res.draft);
      setReconcileNote(res.message);
      toast(res.found ? "Found in your Sent mail." : "Not found in your Sent mail.");
    } catch (e) { setError(e); } finally { setBusy(null); }
  }

  async function notSent() {
    setBusy("unsent");
    setError(null);
    try {
      const d = await markUnsent(draftId);
      setCurrent(d);
      setConfirmUnsent(false);
      setReconcileNote("Marked as not sent. You can review the draft and send it again.");
      toast.success("Marked as not sent.");
    } catch (e) { setError(e); setConfirmUnsent(false); } finally { setBusy(null); }
  }

  const rendered = preview?.rendered;
  const warnings = [...(current?.warnings ?? []), ...(preview?.issues ?? []).filter((i) => !i.blocking).map((i) => i.message)];
  const blockers = blockingIssues(preview?.issues ?? []);
  const stillUnknown = current?.status === "UNKNOWN";
  const undecided = !result || result.outcome === "unknown";
  const final = current?.status === "SENT" ? outcomeInfo("sent", "")
    : undecided && stillUnknown ? outcomeInfo("unknown", result?.message ?? "")
    : undecided && current ? { kind: "not_sent" as const, tone: "neutral" as const, title: "Marked as not sent", detail: "You told us this message was not sent. It was not retried." }
    : result ? outcomeInfo(result.outcome, result.message) : null;
  const showOutcome = phase === "result" && final;
  const Icon = final?.kind === "sent" ? Check : final?.kind === "unknown" ? CircleHelp : AlertTriangle;

  return (
    <Dialog open onOpenChange={(open) => { if (!open && phase !== "sending") { if (phase === "result" || phase === "error") onClose(current ?? undefined); else void cancel(); } }}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl" onInteractOutside={(e) => e.preventDefault()}>
        <DialogHeader>
          <DialogTitle>{showOutcome ? "Send result" : "Review and send"}</DialogTitle>
          <DialogDescription>
            {showOutcome ? "This is what the server reported." : "Nothing has been sent yet. This is exactly what will be sent if you confirm."}
          </DialogDescription>
        </DialogHeader>

        <div aria-live="polite">
          {phase === "loading" && <Spinner label="Preparing the review…" />}
          {phase === "sending" && <Spinner label="Sending… please wait, do not close this window." />}
        </div>

        {phase === "error" && <ErrorNotice error={error} />}

        {(phase === "review" || phase === "sending") && request && rendered && (
          <div className="space-y-4">
            {error != null && <ErrorNotice error={error} />}
            {request.summary && <p className="flex gap-2 rounded-lg bg-muted/50 p-3 text-sm"><Info className="mt-0.5 size-4 shrink-0" aria-hidden /><span>{request.summary}</span></p>}
            <dl className="space-y-2 rounded-lg border p-3">
              <Row label="From">{rendered.from ?? "your account"}</Row>
              <Row label="To">{rendered.to.join(", ") || "(none)"}</Row>
              {rendered.cc.length > 0 && <Row label="Cc">{rendered.cc.join(", ")}</Row>}
              {rendered.bcc.length > 0 && <Row label="Bcc">{rendered.bcc.join(", ")}</Row>}
              <Row label="Subject"><span className="font-medium">{rendered.subject || "(no subject)"}</span></Row>
              <Row label="Message"><pre data-testid="rendered-body" className="max-h-64 overflow-y-auto whitespace-pre-wrap break-words font-sans">{rendered.body}</pre></Row>
              <Row label="Attachments">{rendered.attachments.length ? (
                <ul>{rendered.attachments.map((a) => <li key={a.filename}>{a.filename} ({formatBytes(a.size)})</li>)}</ul>
              ) : "None"}</Row>
            </dl>
            {blockers.length > 0 && (
              <ul role="alert" className="space-y-1 rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm">
                {blockers.map((b) => <li key={b.code} className="flex gap-2"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />{b.message}</li>)}
              </ul>
            )}
            {warnings.length > 0 && (
              <ul aria-label="Warnings" className="space-y-1 rounded-lg border border-amber-500/50 p-3 text-sm">
                {warnings.map((w) => <li key={w} className="flex gap-2"><AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />{w}</li>)}
              </ul>
            )}
            <p aria-live="polite" className="text-sm text-muted-foreground">
              {expired ? "This confirmation has expired. Nothing was sent. Start the review again to continue."
                : remaining !== null ? `This confirmation expires in ${formatCountdown(remaining)}.` : null}
            </p>
          </div>
        )}

        {showOutcome && final && current && (
          <div className="space-y-3" role="status">
            <div className={cn("space-y-2 rounded-lg border p-4 text-sm", TONE_CLASS[final.tone])}>
              <p className="flex items-center gap-2 font-semibold"><Icon className="size-4" aria-hidden />{final.title}</p>
              <p className="text-foreground">{final.detail}</p>
              {current.status === "SENT" && (
                <p className="text-foreground">Sent {formatWhen(current.sent_at)}{current.provider_message_id ? <> · provider message id <code>{current.provider_message_id}</code></> : null}</p>
              )}
            </div>
            {reconcileNote && <p className="rounded-lg bg-muted/50 p-3 text-sm" aria-live="polite">{reconcileNote}</p>}
            {error != null && <ErrorNotice error={error} />}
            {stillUnknown && (
              <div className="flex flex-wrap items-center gap-2">
                <Button type="button" onClick={reconcile} disabled={busy !== null}>Check my Sent mail</Button>
                <Button type="button" variant="outline" onClick={() => setConfirmUnsent(true)} disabled={busy !== null}>It was not sent</Button>
                {busy === "reconcile" && <Spinner label="Looking in your Sent mail…" />}
              </div>
            )}
          </div>
        )}

        <DialogFooter>
          {(phase === "review" || phase === "sending") && (
            expired ? (
              <>
                <Button type="button" variant="outline" onClick={() => onClose(current ?? undefined)}>Close</Button>
                <Button type="button" onClick={() => void start()}>Start the review again</Button>
              </>
            ) : (
              <>
                <Button type="button" variant="outline" disabled={phase === "sending"} onClick={() => void cancel()}>Cancel</Button>
                <Button type="button" disabled={phase === "sending" || !planHash || blockers.length > 0} onClick={() => void confirm()}>Confirm and send</Button>
              </>
            )
          )}
          {phase === "error" && (
            <>
              <Button type="button" variant="outline" onClick={() => onClose(current ?? undefined)}>Close</Button>
              <Button type="button" onClick={() => void start()}>Try again</Button>
            </>
          )}
          {phase === "result" && <Button type="button" onClick={() => onClose(current ?? undefined)}>Close</Button>}
        </DialogFooter>

        <Dialog open={confirmUnsent} onOpenChange={(v) => busy === null && setConfirmUnsent(v)}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Mark this email as not sent?</DialogTitle>
              <DialogDescription>
                Only do this if you checked your Sent mail and the message is not there. If it was actually sent, sending it again will deliver a duplicate to the recipients.
              </DialogDescription>
            </DialogHeader>
            <DialogFooter className="items-center">
              {busy === "unsent" && <Spinner label="Saving…" />}
              <Button type="button" variant="outline" disabled={busy !== null} onClick={() => setConfirmUnsent(false)}>Keep as unknown</Button>
              <Button type="button" variant="destructive" disabled={busy !== null} onClick={() => void notSent()}>Yes, it was not sent</Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      </DialogContent>
    </Dialog>
  );
}
