"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowUp, Eraser, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { MAX_MESSAGE_LENGTH } from "@/schemas/chat";

interface Props {
  /** Return an error string to reject the message (input is kept), or null/undefined on success. */
  onSend: (text: string) => Promise<string | null | void> | string | null | void;
  loading?: boolean;
  disabled?: boolean;
  autoFocusKey?: string | null;
}

export function Composer({ onSend, loading = false, disabled = false, autoFocusKey }: Props) {
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);
  const ref = useRef<HTMLTextAreaElement>(null);
  const busy = loading || disabled;

  // Auto-grow up to ~8 lines.
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [value]);

  useEffect(() => {
    ref.current?.focus();
  }, [autoFocusKey]);

  async function submit() {
    if (busy) return; // block duplicate submissions while a request is processing
    if (!value.trim()) {
      setError("Type a message first.");
      return;
    }
    const text = value;
    setError(null);
    setValue("");
    const result = await onSend(text);
    if (typeof result === "string") {
      setValue(text);
      setError(result);
    }
    ref.current?.focus();
  }

  const remaining = MAX_MESSAGE_LENGTH - value.length;
  const nearLimit = remaining <= 500;

  return (
    <form
      className="mx-auto w-full max-w-3xl px-4 pb-4"
      onSubmit={(e) => { e.preventDefault(); void submit(); }}
    >
      <div className="rounded-2xl border bg-card p-2 shadow-sm transition-shadow focus-within:border-gold/60 focus-within:ring-[3px] focus-within:ring-gold/15">
        <Textarea
          ref={ref}
          value={value}
          rows={1}
          maxLength={MAX_MESSAGE_LENGTH}
          placeholder="Message LifeOS AI…"
          aria-label="Message"
          aria-invalid={!!error}
          aria-describedby="composer-hint"
          className="max-h-[200px] min-h-10 px-2 py-2 text-[15px]"
          onChange={(e) => { setValue(e.target.value); if (error) setError(null); }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              void submit();
            }
          }}
        />
        <div className="flex items-center justify-between gap-2 px-1">
          <div id="composer-hint" className="text-xs text-muted-foreground">
            {error ? <span role="alert" className="text-destructive">{error}</span> : <span className="max-sm:hidden">Enter to send · Shift+Enter for a new line</span>}
          </div>
          <div className="flex items-center gap-1">
            {nearLimit && <span className={`text-xs ${remaining < 0 ? "text-destructive" : "text-muted-foreground"}`} aria-live="polite">{remaining} left</span>}
            {value && (
              <Button type="button" variant="ghost" size="icon-sm" aria-label="Clear input" onClick={() => { setValue(""); setError(null); ref.current?.focus(); }}>
                <Eraser />
              </Button>
            )}
            <Button type="submit" size="icon-sm" aria-label="Send message" disabled={busy || !value.trim()}>
              {loading ? <Loader2 className="animate-spin" /> : <ArrowUp />}
            </Button>
          </div>
        </div>
      </div>
    </form>
  );
}
