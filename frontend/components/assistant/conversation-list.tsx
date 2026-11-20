"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Archive, ArchiveRestore, MessageSquare, MoreHorizontal, Pencil, Search, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { DeleteDialog, RenameDialog } from "@/components/assistant/conversation-dialogs";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useDebounce } from "@/hooks/use-debounce";
import { relativeTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useChatStore } from "@/stores/chat-store";
import { useConversationStore } from "@/stores/conversation-store";
import type { Conversation } from "@/types";

interface Props {
  activeId: string | null;
  onNavigate?: () => void;
}

export function ConversationList({ activeId, onNavigate }: Props) {
  const router = useRouter();
  const { items, loading, error, view, setQuery, setView, refresh, rename, setStatus, remove } = useConversationStore();
  const [search, setSearch] = useState("");
  const debounced = useDebounce(search, 300);
  const [renaming, setRenaming] = useState<Conversation | null>(null);
  const [deleting, setDeleting] = useState<Conversation | null>(null);

  useEffect(() => {
    setQuery(debounced);
    void refresh();
  }, [debounced, view, setQuery, refresh]);

  function leaveIfActive(id: string) {
    if (id === activeId) {
      useChatStore.getState().reset();
      router.push("/assistant");
    }
  }

  async function toggleArchive(c: Conversation) {
    try {
      await setStatus(c.id, c.status === "archived" ? "active" : "archived");
      toast.success(c.status === "archived" ? "Conversation restored" : "Conversation archived");
      leaveIfActive(c.id);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Action failed");
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2">
      <div className="relative px-3">
        <Search className="pointer-events-none absolute top-1/2 left-6 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
        <Input
          aria-label="Search conversations"
          placeholder="Search conversations"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="h-9 pr-8 pl-8"
        />
        {search && (
          <button type="button" aria-label="Clear search" onClick={() => setSearch("")} className="absolute top-1/2 right-5 -translate-y-1/2 text-muted-foreground hover:text-foreground">
            <X className="size-4" />
          </button>
        )}
      </div>

      <div className="flex gap-1 px-3" role="tablist" aria-label="Conversation filter">
        {(["active", "archived"] as const).map((v) => (
          <button
            key={v}
            role="tab"
            aria-selected={view === v}
            onClick={() => setView(v)}
            className={cn("rounded-md px-2.5 py-1 text-xs font-medium capitalize transition-colors", view === v ? "bg-accent text-accent-foreground" : "text-muted-foreground hover:text-foreground")}
          >
            {v === "active" ? "Chats" : "Archived"}
          </button>
        ))}
      </div>

      <nav aria-label="Conversations" className="min-h-0 flex-1 space-y-0.5 overflow-y-auto px-2 pb-2">
        {loading && items.length === 0 && Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="mx-1 h-12" />)}
        {error && <p role="alert" className="px-2 text-xs text-destructive">{error}</p>}
        {!loading && !error && items.length === 0 && (
          <p className="px-3 py-6 text-center text-xs text-muted-foreground">
            {debounced ? "No conversations match your search." : view === "archived" ? "No archived conversations." : "No conversations yet. Start a new chat!"}
          </p>
        )}
        {items.map((c) => (
          <div key={c.id} className={cn("group relative flex items-center rounded-lg transition-colors hover:bg-accent/60", c.id === activeId && "bg-accent")}>
            <Link
              href={`/assistant?c=${c.id}`}
              onClick={onNavigate}
              aria-current={c.id === activeId ? "page" : undefined}
              className="flex min-w-0 flex-1 items-start gap-2 rounded-lg px-2.5 py-2 outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <MessageSquare className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
              <span className="min-w-0 flex-1">
                <span className="flex items-baseline justify-between gap-2">
                  <span className="truncate text-sm font-medium">{c.title}</span>
                  <span className="shrink-0 text-[10px] text-muted-foreground">{relativeTime(c.last_message_at ?? c.updated_at)}</span>
                </span>
                {c.last_message_preview && <span className="block truncate text-xs text-muted-foreground">{c.last_message_preview}</span>}
              </span>
            </Link>
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="ghost" size="icon-sm" aria-label={`Options for ${c.title}`} className="mr-1 size-7 shrink-0 opacity-0 group-hover:opacity-100 focus-visible:opacity-100 data-[state=open]:opacity-100 max-md:opacity-100">
                  <MoreHorizontal />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onSelect={() => setRenaming(c)}><Pencil />Rename</DropdownMenuItem>
                <DropdownMenuItem onSelect={() => void toggleArchive(c)}>
                  {c.status === "archived" ? <ArchiveRestore /> : <Archive />}
                  {c.status === "archived" ? "Restore" : "Archive"}
                </DropdownMenuItem>
                <DropdownMenuItem variant="destructive" onSelect={() => setDeleting(c)}><Trash2 />Delete</DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        ))}
      </nav>

      {renaming && (
        <RenameDialog
          key={renaming.id}
          open
          initialTitle={renaming.title}
          onOpenChange={(o) => !o && setRenaming(null)}
          onSubmit={async (title) => { await rename(renaming.id, title); toast.success("Conversation renamed"); }}
        />
      )}
      {deleting && (
        <DeleteDialog
          open
          title={deleting.title}
          onOpenChange={(o) => !o && setDeleting(null)}
          onConfirm={async () => { await remove(deleting.id); toast.success("Conversation deleted"); leaveIfActive(deleting.id); }}
        />
      )}
    </div>
  );
}
