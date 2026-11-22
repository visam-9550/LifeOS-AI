"use client";

import { useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, CircleX, Loader2, RefreshCw, Search, Trash2, Upload } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { TextField } from "@/components/finance/fields";
import { EmptyState, ErrorState, errorMessage, LoadingBlock, Notes, SectionCard, Spinner } from "@/components/finance/ui-states";
import { ConfirmDialog, formatDate } from "@/components/learning/mentor-shared";
import { useAsync } from "@/hooks/use-async";
import { checkDocumentUpload, formatBytes } from "@/lib/learning-mentor-text";
import { deleteDocument, listDocuments, reindexDocument, searchDocuments, uploadDocument } from "@/services/learning-mentor";
import type { DocumentStatus, LearningDocument, SearchResult } from "@/types/learning-mentor";

const STATUS = {
  indexed: { Icon: CheckCircle2, label: "Indexed" },
  failed: { Icon: CircleX, label: "Failed" },
  processing: { Icon: Loader2, label: "Processing" },
} as const;

function StatusBadge({ status }: { status: DocumentStatus }) {
  const s = STATUS[status] ?? STATUS.processing;
  return <Badge variant={status === "failed" ? "default" : "secondary"}><s.Icon className={status === "processing" ? "size-3 animate-spin" : "size-3"} aria-hidden />{s.label}</Badge>;
}

function DocumentRow({ doc, onChanged, onDelete }: { doc: LearningDocument; onChanged: () => void; onDelete: (d: LearningDocument) => void }) {
  const [busy, setBusy] = useState(false);
  async function reindex() {
    setBusy(true);
    try {
      await reindexDocument(doc.id);
      toast.success("Re-indexed.");
      onChanged();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <li className="space-y-1.5 rounded-lg border p-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate font-medium">{doc.title}</p>
          <p className="text-xs text-muted-foreground">{doc.filename} · {formatBytes(doc.size_bytes)} · added {formatDate(doc.created_at)}</p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge status={doc.status} />
          <Button type="button" variant="outline" size="sm" disabled={busy} onClick={() => void reindex()}>{busy ? <Loader2 className="animate-spin" /> : <RefreshCw />}Re-index<span className="sr-only">: {doc.title}</span></Button>
          <Button type="button" variant="ghost" size="icon-sm" aria-label={`Delete ${doc.title}`} onClick={() => onDelete(doc)}><Trash2 /></Button>
        </div>
      </div>
      <p className="text-xs text-muted-foreground">{doc.chunk_count} passage{doc.chunk_count === 1 ? "" : "s"} · embedding model: {doc.embedding_model ?? "none"}</p>
      {doc.needs_reindex && <p className="flex items-center gap-1.5 text-xs font-medium"><AlertTriangle className="size-3.5" aria-hidden />Out of date: re-index to use the current embedding model. Search results may be stale until then.</p>}
      {doc.suspicious_chunks > 0 && <p className="flex items-center gap-1.5 text-xs font-medium"><AlertTriangle className="size-3.5" aria-hidden />{doc.suspicious_chunks} passage{doc.suspicious_chunks === 1 ? "" : "s"} look like instructions and are excluded from answers.</p>}
      {doc.status === "failed" && doc.error && <p role="alert" className="text-xs text-destructive">{doc.error}</p>}
    </li>
  );
}

function SearchBox({ hasDocuments }: { hasDocuments: boolean }) {
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SearchResult | null>(null);

  async function run(e: React.FormEvent) {
    e.preventDefault();
    if (!query.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      setResult(await searchDocuments(query.trim()));
    } catch (err) {
      setError(errorMessage(err));
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SectionCard title="Test search" description="See which passages of your documents the tutor could draw on for a question.">
      <form onSubmit={(e) => void run(e)} className="flex flex-wrap items-end gap-3">
        <div className="min-w-56 flex-1"><TextField id="doc-q" label="Search query" value={query} maxLength={500} onChange={(e) => setQuery(e.target.value)} /></div>
        <Button type="submit" disabled={busy || !query.trim() || !hasDocuments}><Search />Search</Button>
        {busy && <Spinner label="Searching" />}
      </form>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {result && (
        <div className="space-y-3">
          {result.hits.length === 0 ? <EmptyState title="No matching passages" hint="Nothing in your indexed documents matched that query." /> : (
            <ol className="space-y-2">{result.hits.map((h) => (
              <li key={h.chunk_id} className="space-y-1 rounded-lg border p-3 text-sm">
                <p className="font-medium">[{h.n}] {h.title}{h.section ? ` > ${h.section}` : ""}</p>
                <p className="text-xs tabular-nums text-muted-foreground">Score {h.score.toFixed(3)} · vector {h.vector_score.toFixed(3)} · keyword {h.lexical_score.toFixed(3)}</p>
                <p className="whitespace-pre-wrap break-words text-muted-foreground">{h.text}</p>
              </li>
            ))}</ol>
          )}
          <Notes notes={[
            result.note,
            ...(result.excluded_suspicious > 0 ? [`${result.excluded_suspicious} passage(s) that look like instructions were excluded.`] : []),
            ...(result.stale_documents > 0 ? [`${result.stale_documents} document(s) need re-indexing, so results may be incomplete.`] : []),
          ].filter(Boolean)} />
        </div>
      )}
    </SectionCard>
  );
}

export function DocumentsTab() {
  const list = useAsync((s) => listDocuments(s), []);
  const [title, setTitle] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [toDelete, setToDelete] = useState<LearningDocument | null>(null);
  const [deleting, setDeleting] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  async function onFile(file: File | undefined) {
    if (!file) return;
    const problem = checkDocumentUpload(file);
    if (problem) {
      setUploadError(problem);
      if (input.current) input.current.value = "";
      return;
    }
    setUploadError(null);
    setUploading(true);
    try {
      const doc = await uploadDocument(file, title);
      if (doc.status === "failed") toast.error(doc.error ?? "The document could not be indexed.");
      else toast.success("Uploaded and indexed.");
      setTitle("");
      list.reload();
    } catch (e) {
      setUploadError(errorMessage(e));
    } finally {
      setUploading(false);
      if (input.current) input.current.value = "";
    }
  }

  async function confirmDelete() {
    if (!toDelete) return;
    setDeleting(true);
    try {
      await deleteDocument(toDelete.id);
      toast.success("Document deleted.");
      setToDelete(null);
      list.reload();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setDeleting(false);
    }
  }

  const items = list.data?.items ?? [];
  return (
    <div className="space-y-6">
      <SectionCard title="Upload a document" description="Text, Markdown or source code, up to 2 MB. PDF is not supported yet: export it as text first.">
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-56 flex-1"><TextField id="doc-title" label="Title (optional)" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} /></div>
          <input ref={input} type="file" className="sr-only" aria-label="Choose a document" accept=".txt,.md,.markdown,.rst,.py,.js,.ts,.tsx,.jsx,.java,.go,.rs,.c,.cpp,.h,.cs,.rb,.php,.sql,.json,.yaml,.yml,.toml,.html,.css,.sh,text/*"
                 onChange={(e) => void onFile(e.target.files?.[0])} />
          <Button type="button" disabled={uploading} onClick={() => input.current?.click()}>{uploading ? <Loader2 className="animate-spin" /> : <Upload />}Choose file</Button>
          {uploading && <Spinner label="Uploading and indexing" />}
        </div>
        {uploadError && <p role="alert" className="text-sm text-destructive">{uploadError}</p>}
      </SectionCard>

      <SectionCard title="Your documents">
        {list.loading && !list.data ? <LoadingBlock label="Loading documents" /> : list.error ? <ErrorState error={list.error} onRetry={list.reload} />
          : items.length === 0 ? <EmptyState title="No documents yet" hint="Upload notes or code and the tutor can cite them in its answers." />
          : <ul className="space-y-3">{items.map((d) => <DocumentRow key={d.id} doc={d} onChanged={list.reload} onDelete={setToDelete} />)}</ul>}
        <Notes notes={[list.data?.note ?? "Your documents are private to you."]} />
      </SectionCard>

      <SearchBox hasDocuments={items.some((d) => d.status === "indexed")} />

      {toDelete && <ConfirmDialog title={`Delete ${toDelete.title}?`} description="The document and its indexed passages are removed. Past tutor answers that cited it keep their text." confirmLabel="Delete document" busy={deleting} onConfirm={() => void confirmDelete()} onClose={() => setToDelete(null)} />}
    </div>
  );
}
