"use client";

import { useState } from "react";
import { Paperclip, Sparkles, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ErrorNotice, TONES } from "@/components/email/drafts-shared";
import { ToolbarSelect } from "@/components/finance/fields";
import { Spinner } from "@/components/finance/ui-states";
import { ALLOWED_EXTENSIONS, checkAttachment, formatBytes, MAX_ATTACHMENTS } from "@/lib/email-drafts-helpers";
import { removeDraftAttachment, rewriteDraft, suggestSubjects, uploadDraftAttachment } from "@/services/email-drafts";
import type { Draft, RewriteInput, Tone } from "@/types/email-drafts";

interface ToolProps {
  draft: Draft;
  disabled: boolean;
  /** Saves unsaved edits first so the tool works on what is on screen. Rejects when saving fails. */
  ensureSaved: () => Promise<Draft>;
  onDraft: (draft: Draft) => void;
}

export function RewriteTools({ disabled, ensureSaved, onDraft }: ToolProps) {
  const [tone, setTone] = useState<Tone>("friendly");
  const [custom, setCustom] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function run(input: RewriteInput) {
    setBusy(true);
    setError(null);
    try {
      const saved = await ensureSaved();
      onDraft(await rewriteDraft(saved.id, input));
      toast.success("Rewritten. You can restore the previous version if you prefer it.");
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  const off = disabled || busy;
  return (
    <section aria-labelledby="rw-h" className="space-y-3 rounded-xl border p-4 bg-card shadow-xs">
      <h3 id="rw-h" className="flex items-center gap-2 text-sm font-semibold"><Sparkles className="size-4" aria-hidden />Improve the text</h3>
      <p className="text-xs text-muted-foreground">
        A rewrite changes wording only. If it would add new facts, names, dates or numbers the server rejects it and your draft stays as it is.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" size="sm" variant="outline" disabled={off} onClick={() => void run({ mode: "grammar" })}>Fix grammar</Button>
        <Button type="button" size="sm" variant="outline" disabled={off} onClick={() => void run({ mode: "shorten" })}>Make shorter</Button>
        <Button type="button" size="sm" variant="outline" disabled={off} onClick={() => void run({ mode: "expand" })}>Make longer</Button>
        <ToolbarSelect label="Tone" value={tone} onChange={(e) => setTone(e.target.value as Tone)} options={TONES} disabled={off} />
        <Button type="button" size="sm" variant="outline" disabled={off} onClick={() => void run({ mode: "tone", tone })}>Change tone</Button>
      </div>
      <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); if (custom.trim()) void run({ mode: "custom", instruction: custom.trim() }); }}>
        <Input aria-label="Custom rewrite instruction" className="min-w-48 flex-1" maxLength={1000} placeholder="e.g. Make it less formal" value={custom} onChange={(e) => setCustom(e.target.value)} disabled={off} />
        <Button type="submit" size="sm" disabled={off || !custom.trim()}>Rewrite</Button>
      </form>
      <div aria-live="polite">{busy && <Spinner label="Rewriting…" />}</div>
      {error != null && <ErrorNotice error={error} />}
    </section>
  );
}

export function SubjectIdeas({ draft, disabled, onApply }: { draft: Draft; disabled: boolean; onApply: (subject: string) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [ideas, setIdeas] = useState<{ subjects: string[]; note: string } | null>(null);

  async function load() {
    setBusy(true);
    setError(null);
    try {
      setIdeas(await suggestSubjects(draft.id));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="space-y-2">
      <Button type="button" size="sm" variant="outline" disabled={disabled || busy} onClick={() => void load()}><Sparkles />Suggest subjects</Button>
      <div aria-live="polite">{busy && <Spinner label="Thinking of subjects…" />}</div>
      {error != null && <ErrorNotice error={error} />}
      {ideas && (
        <div className="space-y-1.5">
          <p className="text-xs text-muted-foreground">{ideas.note || "Options only: none is applied until you choose one."}</p>
          {ideas.subjects.length === 0 && <p className="text-sm text-muted-foreground">No suggestions this time.</p>}
          <ul className="flex flex-col items-start gap-1.5">
            {ideas.subjects.map((s) => (
              <li key={s}><Button type="button" size="sm" variant="ghost" className="h-auto whitespace-normal border text-left" disabled={disabled} onClick={() => { onApply(s); toast("Subject applied. Save to keep it."); }}>{s}</Button></li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export function AttachmentsPanel({ draft, disabled, onDraft }: Omit<ToolProps, "ensureSaved">) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [scans, setScans] = useState<Record<string, string>>({});

  async function onFile(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setError(null);
    const issue = checkAttachment(file, draft.attachments);
    setProblem(issue);
    if (issue) return;
    setBusy("Uploading…");
    try {
      const res = await uploadDraftAttachment(draft.id, file);
      setScans((s) => ({ ...s, [res.attachment.id]: res.attachment.scan_status }));
      onDraft(res.draft);
      toast.success(`${file.name} attached.`);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  }

  async function remove(id: string, name: string) {
    setBusy("Removing…");
    setError(null);
    try {
      onDraft(await removeDraftAttachment(draft.id, id));
      toast(`${name} removed.`);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  }

  return (
    <section aria-labelledby="att-h" className="space-y-3 rounded-xl border p-4 bg-card shadow-xs">
      <h3 id="att-h" className="flex items-center gap-2 text-sm font-semibold"><Paperclip className="size-4" aria-hidden />Attachments</h3>
      <p className="text-xs text-muted-foreground">
        Files are only attached when you add them here, never automatically. Up to {MAX_ATTACHMENTS} files and 10 MB in total. Allowed: {ALLOWED_EXTENSIONS.map((e) => `.${e}`).join(" ")}.
      </p>
      {draft.attachments.length === 0 ? <p className="text-sm text-muted-foreground">No attachments.</p> : (
        <ul className="divide-y rounded-lg border">
          {draft.attachments.map((a) => (
            <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 p-2.5 text-sm">
              <span className="min-w-0">
                <span className="break-all font-medium">{a.filename}</span>
                <span className="text-muted-foreground"> · {formatBytes(a.size)}{scans[a.id] ? ` · ${scans[a.id] === "clean" ? "Scanned: clean" : "Not scanned"}` : ""}</span>
                {a.warning && <span className="block text-xs text-amber-800 dark:text-amber-300">Warning: {a.warning}</span>}
              </span>
              <Button type="button" size="sm" variant="ghost" disabled={disabled || busy !== null} onClick={() => void remove(a.id, a.filename)} aria-label={`Remove ${a.filename}`}><X />Remove</Button>
            </li>
          ))}
        </ul>
      )}
      <div className="grid gap-1.5">
        <label htmlFor="att-file" className="text-sm font-medium">Add an attachment</label>
        <Input id="att-file" type="file" disabled={disabled || busy !== null || draft.attachments.length >= MAX_ATTACHMENTS} onChange={(e) => void onFile(e)} />
      </div>
      <div aria-live="polite">{busy && <Spinner label={busy} />}</div>
      {problem && <p role="alert" className="text-sm text-destructive">{problem}</p>}
      {error != null && <ErrorNotice error={error} />}
    </section>
  );
}
