"use client";

import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { History, Plus, Send } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { type ChatMessage, TutorMessageView } from "@/components/learning/tutor-message";
import { ErrorState, EmptyState, errorMessage, LoadingBlock, SectionCard, Spinner } from "@/components/finance/ui-states";
import { formatDate } from "@/components/learning/mentor-shared";
import { useAsync } from "@/hooks/use-async";
import { cleanCitations } from "@/lib/learning-mentor-text";
import { askTutor, getTutorSession, listDocuments, listTutorSessions } from "@/services/learning-mentor";
import type { TutorMessage } from "@/types/learning-mentor";

const MAX_LEN = 4000;
let counter = 0;
const nextId = () => `m${++counter}`;

/** Hint ordinals are derived from the order of hint replies in this conversation. */
function withHintNumbers(messages: ChatMessage[]): ChatMessage[] {
  let hints = 0;
  return messages.map((m) => (m.role === "assistant" && m.mode === "hint" ? { ...m, hintNumber: ++hints } : m));
}

function fromStored(messages: TutorMessage[]): ChatMessage[] {
  return withHintNumbers(messages.map((m) => ({ id: nextId(), role: m.role, content: m.content, mode: m.mode, citations: cleanCitations(m.citations) })));
}

export function TutorTab() {
  const params = useSearchParams();
  const [sessionId, setSessionId] = useState<string | undefined>();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [lessonId, setLessonId] = useState(params.get("lesson") ?? "");
  const [useDocs, setUseDocs] = useState(true);
  const [pick, setPick] = useState<string[]>([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [opening, setOpening] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const docs = useAsync((s) => listDocuments(s), []);
  const sessions = useAsync((s) => listTutorSessions(s), []);
  const indexed = (docs.data?.items ?? []).filter((d) => d.status === "indexed");

  useEffect(() => { end.current?.scrollIntoView?.({ block: "end" }); }, [messages.length]);

  async function send() {
    const text = input.trim();
    if (!text || sending) return;
    if (text.length > MAX_LEN) return setError(`Messages can be up to ${MAX_LEN} characters.`);
    setError(null);
    setSending(true);
    const userMsg: ChatMessage = { id: nextId(), role: "user", content: text };
    setMessages((m) => [...m, userMsg]);
    setInput("");
    try {
      const reply = await askTutor({
        message: text, use_documents: useDocs,
        ...(sessionId ? { session_id: sessionId } : {}),
        ...(lessonId.trim() ? { lesson_id: lessonId.trim() } : {}),
        ...(useDocs && pick.length ? { document_ids: pick } : {}),
      });
      setSessionId(reply.session_id);
      setMessages((m) => withHintNumbers([...m, {
        id: nextId(), role: "assistant", content: reply.answer, mode: reply.mode, citations: cleanCitations(reply.citations),
        meta: { note: reply.note, requestedDocuments: useDocs, usedDocuments: reply.used_documents, excludedSuspicious: reply.excluded_suspicious },
      }]));
      sessions.reload();
    } catch (e) {
      // Put the text back so nothing typed is lost, and drop the optimistic message that was never answered.
      setMessages((m) => m.filter((x) => x.id !== userMsg.id));
      setInput(text);
      setError(errorMessage(e));
      toast.error(errorMessage(e));
    } finally {
      setSending(false);
    }
  }

  async function open(id: string) {
    setOpening(true);
    setError(null);
    try {
      const s = await getTutorSession(id);
      setSessionId(s.id);
      setLessonId(s.lesson_id ?? "");
      setMessages(fromStored(s.messages));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setOpening(false);
    }
  }

  function reset() {
    setSessionId(undefined);
    setMessages([]);
    setError(null);
  }

  function toggleDoc(id: string) {
    setPick((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_16rem]">
      <SectionCard title="AI tutor" description="Ask about a concept or a lesson. Answers are AI-generated; any code was not run, so check it yourself."
                   actions={<Button type="button" variant="outline" size="sm" onClick={reset}><Plus />New conversation</Button>}>
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="grid gap-1.5">
            <Label htmlFor="tutor-lesson">Lesson context (optional)</Label>
            <Input id="tutor-lesson" value={lessonId} onChange={(e) => setLessonId(e.target.value)} maxLength={80} placeholder="roadmap id:lesson id (from a lesson link)" />
          </div>
          <div className="flex items-end gap-3">
            <Switch id="tutor-docs" checked={useDocs} onCheckedChange={setUseDocs} />
            <Label htmlFor="tutor-docs">Use my documents</Label>
          </div>
        </div>
        {useDocs && (
          <fieldset className="space-y-1.5 text-sm">
            <legend className="text-xs text-muted-foreground">Limit to specific documents (none ticked = search all indexed documents)</legend>
            {docs.loading && !docs.data ? <Spinner label="Loading documents" /> : docs.error ? <ErrorState error={docs.error} onRetry={docs.reload} />
              : indexed.length === 0 ? <p className="text-xs text-muted-foreground">You have no indexed documents yet. Add some in the Documents tab.</p>
              : <div className="flex flex-wrap gap-x-4 gap-y-1">{indexed.map((d) => (
                <label key={d.id} className="flex items-center gap-1.5"><input type="checkbox" checked={pick.includes(d.id)} onChange={() => toggleDoc(d.id)} />{d.title}</label>
              ))}</div>}
          </fieldset>
        )}

        <div className="space-y-3" aria-live="polite" aria-label="Conversation">
          {opening && <LoadingBlock lines={2} label="Opening conversation" />}
          {!opening && messages.length === 0 && <EmptyState title="Ask your first question" hint="Try: Explain how closures work. Asking for the answer gives hints first; the full solution comes after two hints." />}
          {messages.map((m) => <TutorMessageView key={m.id} message={m} />)}
          {sending && <Spinner label="The tutor is thinking" />}
          <div ref={end} />
        </div>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}

        <form onSubmit={(e) => { e.preventDefault(); void send(); }} className="space-y-2">
          <Label htmlFor="tutor-input" className="sr-only">Your message</Label>
          <Textarea id="tutor-input" value={input} rows={3} maxLength={MAX_LEN + 500} onChange={(e) => setInput(e.target.value)} disabled={sending}
                    onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(); } }}
                    placeholder="Ask the tutor (Enter to send, Shift+Enter for a new line). Do not paste passwords or keys." className="rounded-lg border p-3" />
          <div className="flex items-center justify-between gap-3">
            <span className="text-xs tabular-nums text-muted-foreground">{input.length} / {MAX_LEN}</span>
            <Button type="submit" disabled={sending || !input.trim()}><Send />Send</Button>
          </div>
        </form>
      </SectionCard>

      <aside className="space-y-3" aria-label="Previous conversations">
        <h2 className="flex items-center gap-2 text-sm font-semibold"><History className="size-4" aria-hidden />Previous conversations</h2>
        {sessions.loading && !sessions.data ? <LoadingBlock lines={2} label="Loading conversations" /> : sessions.error ? <ErrorState error={sessions.error} onRetry={sessions.reload} />
          : (sessions.data?.items.length ?? 0) === 0 ? <p className="text-sm text-muted-foreground">No earlier conversations.</p>
          : <ul className="space-y-1.5">{sessions.data!.items.map((s) => (
            <li key={s.id}>
              <button type="button" onClick={() => void open(s.id)} aria-current={s.id === sessionId} className="w-full rounded-lg border p-2 text-left text-xs hover:bg-accent aria-[current=true]:border-primary">
                <span className="line-clamp-2 font-medium">{s.preview || "Conversation"}</span>
                <span className="text-muted-foreground">{s.turns} turn{s.turns === 1 ? "" : "s"} · {formatDate(s.updated_at)}</span>
              </button>
            </li>
          ))}</ul>}
      </aside>
    </div>
  );
}
