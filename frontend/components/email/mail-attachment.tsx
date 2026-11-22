"use client";

import { useState } from "react";
import { AlertTriangle, FileText, Paperclip, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { errorMessage, Spinner } from "@/components/finance/ui-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatSize } from "@/lib/email-format";
import { readAttachmentText, summarizeAttachment } from "@/services/email";
import type { Attachment, AttachmentSummary, AttachmentText } from "@/types/email";

const UNTRUSTED = "This is the file's own content. It is untrusted and is never treated as instructions.";

export function MailAttachment({ attachment, accountId }: { attachment: Attachment; accountId?: string }) {
  const [busy, setBusy] = useState<"text" | "summary" | null>(null);
  const [text, setText] = useState<AttachmentText | null>(null);
  const [summary, setSummary] = useState<AttachmentSummary | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  async function run(kind: "text" | "summary") {
    setBusy(kind);
    setFailure(null);
    try {
      if (kind === "text") setText(await readAttachmentText(attachment.message_id, attachment.id, accountId));
      else {
        setSummary(await summarizeAttachment(attachment.message_id, attachment.id, accountId));
        toast.success("Attachment summarised.");
      }
    } catch (e) {
      setFailure(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  const suspected = !!text?.injection_suspected || !!summary?.injection_suspected;
  return (
    <li className="space-y-2 rounded-lg border p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Paperclip className="size-4 shrink-0 text-muted-foreground" aria-hidden />
        <span className="min-w-0 flex-1 truncate font-medium">{attachment.filename}</span>
        <span className="text-xs text-muted-foreground">{attachment.content_type} · {formatSize(attachment.size)}</span>
        <Badge variant={attachment.readable ? "secondary" : "outline"}>{attachment.readable ? "Readable" : "Not readable"}</Badge>
      </div>
      {attachment.warning && <p className="flex gap-2 text-xs text-destructive"><AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden />Warning: {attachment.warning}</p>}
      {attachment.readable && (
        <div className="flex flex-wrap gap-2">
          <Button type="button" size="sm" variant="outline" disabled={busy !== null} onClick={() => run("text")}><FileText />Read text</Button>
          <Button type="button" size="sm" variant="outline" disabled={busy !== null} onClick={() => run("summary")}><Sparkles />Summarise</Button>
          {busy && <span aria-live="polite"><Spinner label={busy === "text" ? "Reading the file" : "Summarising with AI"} /></span>}
        </div>
      )}
      {failure && <p role="alert" className="text-xs text-destructive">{failure}</p>}
      {suspected && (
        <p role="alert" className="flex gap-2 rounded bg-destructive/10 p-2 text-xs text-destructive">
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden />This file contains text that looks like instructions aimed at an AI assistant. It was ignored. Treat the file with care.
        </p>
      )}
      {summary && (
        <div className="space-y-1.5 rounded bg-muted/50 p-2 text-xs">
          <p className="whitespace-pre-wrap break-words">{summary.summary}</p>
          {summary.key_points.length > 0 && <ul className="list-disc space-y-0.5 pl-4">{summary.key_points.map((k) => <li key={k} className="whitespace-pre-wrap break-words">{k}</li>)}</ul>}
          {summary.truncated && <p className="text-muted-foreground">Only the first part of the file was used.</p>}
          <p className="text-muted-foreground">{summary.note} {UNTRUSTED}</p>
        </div>
      )}
      {text && (
        <div className="space-y-1.5">
          <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded bg-muted/50 p-2 text-xs">{text.text}</pre>
          {text.truncated && <p className="text-xs text-muted-foreground">The file is long: only the beginning is shown.</p>}
          <p className="text-xs text-muted-foreground">{text.note} {UNTRUSTED}</p>
        </div>
      )}
    </li>
  );
}
