"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowRight, CircleHelp, CornerDownRight, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { FollowUp } from "@/types";

/** The message sent when the user answers: one answer alone, or "question → answer" lines so the assistant can match them up. */
export function composeAnswers(questions: FollowUp["questions"], answers: string[]): string {
  const filled = questions.map((q, i) => ({ q, a: (answers[i] ?? "").trim() })).filter((x) => x.a);
  if (filled.length === 1 && questions.length === 1) return filled[0].a;
  return filled.map(({ q, a }) => `${q.question.replace(/\s*\(.*\)\s*$/, "")} → ${a}`).join("\n");
}

/**
 * Under a reply: the details the assistant still needs (with ready-made answers to pick), suggested next steps and useful links.
 * Only the newest reply is interactive; older ones show their questions as a plain list.
 */
export function FollowUpCard({ followUp, interactive, disabled, onSend }: {
  followUp: FollowUp;
  interactive: boolean;
  disabled?: boolean;
  onSend: (text: string) => void;
}) {
  const questions = followUp.questions;
  const [answers, setAnswers] = useState<string[]>(() => questions.map(() => ""));
  const setAnswer = (i: number, v: string) => setAnswers((prev) => prev.map((x, j) => (j === i ? v : x)));
  const missingRequired = questions.some((q, i) => q.required && !answers[i]?.trim());
  const anyAnswer = answers.some((a) => a.trim());

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (missingRequired || !anyAnswer || disabled) return;
    onSend(composeAnswers(questions, answers));
  }

  return (
    <div className="mt-3 space-y-3">
      {questions.length > 0 && (
        interactive ? (
          <form onSubmit={submit} className="space-y-3 rounded-xl border border-info/25 bg-info/5 p-3.5" aria-label="Details needed">
            <p className="flex items-center gap-2 text-sm font-medium"><CircleHelp className="size-4 text-info" aria-hidden />
              {questions.length === 1 ? "Please answer to continue" : "Please answer these to continue"}
            </p>
            {questions.map((q, i) => (
              <div key={`${q.question}-${i}`} className="space-y-1.5">
                <label htmlFor={`fu-${i}`} className="flex flex-wrap items-baseline gap-2 text-sm">
                  <span className="font-medium">{questions.length > 1 ? `${i + 1}. ` : ""}{q.question}</span>
                  <span className={cn("rounded-full px-1.5 text-[10px] font-semibold tracking-wide uppercase", q.required ? "bg-info/15 text-info" : "bg-muted text-muted-foreground")}>
                    {q.required ? "Required" : "Optional"}
                  </span>
                </label>
                {q.options.length > 0 && (
                  <div className="flex flex-wrap gap-1.5" role="group" aria-label={`Answers for: ${q.question}`}>
                    {q.options.map((o) => (
                      <button key={o} type="button" aria-pressed={answers[i] === o} onClick={() => setAnswer(i, answers[i] === o ? "" : o)} disabled={disabled}
                              className={cn("rounded-full border px-2.5 py-1 text-xs font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50",
                                answers[i] === o ? "border-gold/60 bg-ai text-ai-foreground" : "bg-card hover:border-foreground/20")}>
                        {o}
                      </button>
                    ))}
                  </div>
                )}
                <input id={`fu-${i}`} value={answers[i]} onChange={(e) => setAnswer(i, e.target.value)} disabled={disabled} maxLength={500}
                       placeholder={q.options.length ? "Or type your answer" : "Type your answer"}
                       className="h-9 w-full rounded-lg border border-input bg-card px-3 text-sm shadow-xs outline-none placeholder:text-muted-foreground focus-visible:border-gold focus-visible:ring-[3px] focus-visible:ring-gold/20 disabled:opacity-50" />
              </div>
            ))}
            <Button type="submit" size="sm" disabled={disabled || missingRequired || !anyAnswer}><Send />Send {questions.length > 1 ? "answers" : "answer"}</Button>
          </form>
        ) : (
          <ol className="list-decimal space-y-1 pl-5 text-sm text-muted-foreground" aria-label="Questions asked">
            {questions.map((q, i) => <li key={`${q.question}-${i}`}>{q.question}</li>)}
          </ol>
        )
      )}

      {followUp.links.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {followUp.links.map((l) => <Button key={l.href} asChild size="sm" variant="secondary"><Link href={l.href}>{l.label}<ArrowRight /></Link></Button>)}
        </div>
      )}

      {interactive && followUp.suggestions.length > 0 && (
        <div className="space-y-1.5">
          <p className="text-xs font-medium text-muted-foreground">Suggested next</p>
          <div className="flex flex-wrap gap-1.5">
            {followUp.suggestions.map((s) => (
              <button key={s} type="button" onClick={() => onSend(s)} disabled={disabled}
                      className="group flex items-center gap-1.5 rounded-full border bg-card px-3 py-1.5 text-left text-xs font-medium shadow-xs outline-none transition-[border-color,box-shadow] hover:border-gold/50 hover:shadow-sm focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50">
                <CornerDownRight className="size-3.5 text-gold-ink" aria-hidden />{s}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
