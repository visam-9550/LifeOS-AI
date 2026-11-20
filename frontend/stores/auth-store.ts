import { create } from "zustand";
import type { User } from "@/types";

interface AuthState {
  user: User | null;
  status: "loading" | "authenticated" | "anonymous";
  setUser: (user: User) => void;
  clear: () => void;
}

/** In-memory only. Credentials live in HttpOnly cookies; nothing sensitive is persisted client-side. */
export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  status: "loading",
  setUser: (user) => set({ user, status: "authenticated" }),
  clear: () => set({ user: null, status: "anonymous" }),
}));
