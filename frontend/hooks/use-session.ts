"use client";

import { useCallback, useEffect } from "react";
import { useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import { toast } from "sonner";
import { clearSessionHint } from "@/services/api-client";
import * as authApi from "@/services/auth";
import { useAuthStore } from "@/stores/auth-store";
import { useChatStore } from "@/stores/chat-store";
import { useConversationStore } from "@/stores/conversation-store";
import type { User, UserUpdate } from "@/types";

const TZ_ADOPTED_KEY = "lifeos.tz-adopted";

/**
 * Accounts created before the timezone was sent at sign-up are still on the "UTC" default, so every reminder, due date and plan would be read
 * in UTC. Once per browser, such an account takes the browser's timezone (and says so); after that only Settings changes it.
 */
async function adoptBrowserTimeZone(u: User) {
  const tz = authApi.browserTimeZone();
  if (!tz || tz === "UTC" || u.preferences.timezone !== "UTC") return;
  try {
    if (localStorage.getItem(TZ_ADOPTED_KEY)) return;
    localStorage.setItem(TZ_ADOPTED_KEY, tz);
  } catch {
    return; // no storage: don't risk changing it on every visit
  }
  try {
    const updated = await authApi.updateMe({ preferences: { timezone: tz } });
    useAuthStore.getState().setUser(updated);
    toast.info(`Your time zone is now ${tz}. You can change it in Settings.`);
  } catch {
    /* keep UTC; Settings can change it */
  }
}

/** Loads the signed-in user once (the backend is the source of truth) and syncs the saved theme. */
export function useSessionBootstrap() {
  const { user, status, setUser, clear } = useAuthStore();
  const { setTheme } = useTheme();
  useEffect(() => {
    if (useAuthStore.getState().status === "authenticated") return;
    let cancelled = false;
    authApi
      .getMe()
      .then((u) => {
        if (cancelled) return;
        setUser(u);
        setTheme(u.preferences.theme);
        void adoptBrowserTimeZone(u);
      })
      .catch(() => !cancelled && clear()); // 401s already redirect to /login via the api client
    return () => {
      cancelled = true;
    };
  }, [setUser, clear, setTheme]);
  return { user, status };
}

export function useLogout() {
  const router = useRouter();
  return useCallback(async () => {
    try {
      await authApi.logout();
    } catch {
      /* cookies are cleared server-side when possible; continue locally regardless */
    }
    clearSessionHint();
    useAuthStore.getState().clear();
    useChatStore.getState().reset();
    useConversationStore.setState({ items: [], query: "", view: "active" });
    router.replace("/login");
  }, [router]);
}

export function useUpdateProfile() {
  const { setTheme } = useTheme();
  return useCallback(
    async (patch: UserUpdate) => {
      const previous = useAuthStore.getState().user;
      try {
        const updated = await authApi.updateMe(patch);
        useAuthStore.getState().setUser(updated);
        if (patch.preferences?.theme) setTheme(updated.preferences.theme);
        return true;
      } catch (e) {
        if (previous) useAuthStore.getState().setUser(previous);
        toast.error(e instanceof Error ? e.message : "Could not save your changes.");
        return false;
      }
    },
    [setTheme],
  );
}
