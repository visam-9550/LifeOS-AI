import { create } from "zustand";
import * as api from "@/services/conversations";
import type { Conversation, ConversationStatus } from "@/types";

interface ConversationState {
  items: Conversation[];
  loading: boolean;
  error: string | null;
  query: string;
  view: ConversationStatus;
  setQuery: (q: string) => void;
  setView: (v: ConversationStatus) => void;
  refresh: () => Promise<void>;
  /** Refetch a few seconds later so the async LLM-generated title shows up. */
  refreshSoon: (delays?: number[]) => void;
  rename: (id: string, title: string) => Promise<void>;
  setStatus: (id: string, status: ConversationStatus) => Promise<void>;
  remove: (id: string) => Promise<void>;
}

let controller: AbortController | null = null;

export const useConversationStore = create<ConversationState>((set, get) => ({
  items: [],
  loading: false,
  error: null,
  query: "",
  view: "active",
  setQuery: (query) => set({ query }),
  setView: (view) => set({ view }),

  async refresh() {
    controller?.abort();
    const current = (controller = new AbortController());
    set({ loading: true, error: null });
    try {
      const { query, view } = get();
      const page = await api.listConversations({ q: query.trim() || undefined, status: view }, current.signal);
      if (!current.signal.aborted) set({ items: page.items, loading: false });
    } catch (e) {
      if (current.signal.aborted) return;
      set({ loading: false, error: e instanceof Error ? e.message : "Could not load conversations" });
    }
  },

  refreshSoon(delays = [3000, 8000]) {
    for (const ms of delays) setTimeout(() => void get().refresh(), ms);
  },

  async rename(id, title) {
    const updated = await api.updateConversation(id, { title });
    set((s) => ({ items: s.items.map((c) => (c.id === id ? updated : c)) }));
  },

  async setStatus(id, status) {
    await api.updateConversation(id, { status });
    set((s) => ({ items: s.items.filter((c) => c.id !== id) }));
  },

  async remove(id) {
    await api.deleteConversation(id);
    set((s) => ({ items: s.items.filter((c) => c.id !== id) }));
  },
}));
