"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { Field } from "@/components/finance/fields";
import { errorMessage, Spinner } from "@/components/finance/ui-states";
import { Quote } from "@/components/learning/mentor-shared";
import { reviewMilestone } from "@/services/learning-mentor";
import type { Milestone, MilestoneReview, ReviewLine } from "@/types/learning-mentor";

function Lines({ title, items }: { title: string; items: ReviewLine[] }) {
  return (
    <section className="space-y-1.5" aria-label={title}>
      <h3 className="text-sm font-semibold">{title}</h3>
      {items.length === 0 ? <p className="text-sm text-muted-foreground">Nothing reported.</p> : (
        <ul className="space-y-2 text-sm">{items.map((l, i) => <li key={i}><p>{l.text}</p><Quote text={l.quote} verified={l.quote_verified} /></li>)}</ul>
      )}
    </section>
  );
}

export function ReviewDialog({ projectId, milestone, onClose }: { projectId: string; milestone: Milestone; onClose: () => void }) {
  const [submission, setSubmission] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<MilestoneReview | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!submission.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      setResult(await reviewMilestone(projectId, milestone.id, { submission, ...(code.trim() ? { code } : {}) }));
      toast.success("Review ready.");
    } catch (err) {
      setError(errorMessage(err));
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Review my work: {milestone.title}</DialogTitle>
          <DialogDescription>Describe what you built. Only what you submit is read; nothing is run.</DialogDescription>
        </DialogHeader>
        {result ? (
          <div className="space-y-4">
            <Lines title="Done well" items={result.done_well} />
            <Lines title="Missing" items={result.missing} />
            <Lines title="Possible bugs" items={result.bugs} />
            {result.next_steps.length > 0 && (
              <section className="space-y-1.5" aria-label="Next steps"><h3 className="text-sm font-semibold">Next steps</h3>
                <ul className="list-disc space-y-1 pl-5 text-sm">{result.next_steps.map((t, i) => <li key={i}>{t}</li>)}</ul></section>
            )}
            <p className="rounded-lg bg-muted/50 p-3 text-xs text-muted-foreground">{result.note}{result.executed ? "" : " Code was not run."}</p>
            <DialogFooter><Button type="button" onClick={onClose}>Close</Button></DialogFooter>
          </div>
        ) : (
          <form onSubmit={(e) => void submit(e)} className="space-y-4">
            <Field id="ms-sub" label="What did you build or write?"><Textarea id="ms-sub" rows={5} maxLength={8000} value={submission} onChange={(e) => setSubmission(e.target.value)} className="rounded-lg border p-3" /></Field>
            <Field id="ms-code" label="Code (optional)"><Textarea id="ms-code" rows={6} maxLength={20000} spellCheck={false} wrap="off" value={code} onChange={(e) => setCode(e.target.value)} className="rounded-lg border p-3 font-mono text-xs" /></Field>
            {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
            <DialogFooter className="items-center">
              {busy && <Spinner label="Reviewing" />}
              <Button type="button" variant="outline" disabled={busy} onClick={onClose}>Cancel</Button>
              <Button type="submit" disabled={busy || !submission.trim()}>Get review</Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
