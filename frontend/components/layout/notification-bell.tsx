"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Bell, BellRing, CheckCheck, ListTodo } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { relativeTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { type AppNotification, listNotifications, markAllNotificationsRead, markNotificationRead } from "@/services/notifications";

const POLL_MS = 30_000;

function desktopSupported(): boolean {
  return typeof window !== "undefined" && "Notification" in window;
}

/**
 * The bell in the top bar. Reminders and due tasks arrive here (the server's scheduler creates them); the list is refreshed every 30 seconds and
 * whenever the tab comes back into view. With the user's permission, a new alert is also shown as a desktop notification while LifeOS is open.
 */
export function NotificationBell() {
  const router = useRouter();
  const [items, setItems] = useState<AppNotification[]>([]);
  const [unread, setUnread] = useState(0);
  const [permission, setPermission] = useState<NotificationPermission | "unsupported">(() => (desktopSupported() ? Notification.permission : "unsupported"));
  const seen = useRef<Set<string> | null>(null); // ids already known; null until the first load (which never pops up old alerts)

  const load = useCallback(async () => {
    try {
      const out = await listNotifications();
      setItems(out.items);
      setUnread(out.unread);
      const known = seen.current;
      if (known && desktopSupported() && Notification.permission === "granted") {
        for (const n of out.items.filter((x) => !x.read && !known.has(x.id)).slice(0, 3)) {
          try { new Notification(n.title, { body: n.body ?? undefined, tag: n.id }); } catch { /* some browsers only allow this from a service worker */ }
        }
      }
      seen.current = new Set(out.items.map((x) => x.id));
    } catch {
      // offline or signed out: try again on the next tick
    }
  }, []);

  useEffect(() => {
    const first = setTimeout(() => void load(), 0);
    const t = setInterval(() => void load(), POLL_MS);
    const onFocus = () => { if (document.visibilityState === "visible") void load(); };
    document.addEventListener("visibilitychange", onFocus);
    return () => { clearTimeout(first); clearInterval(t); document.removeEventListener("visibilitychange", onFocus); };
  }, [load]);

  async function open(n: AppNotification) {
    if (!n.read) {
      setItems((prev) => prev.map((x) => (x.id === n.id ? { ...x, read: true } : x)));
      setUnread((u) => Math.max(0, u - 1));
      void markNotificationRead(n.id).catch(() => undefined);
    }
    if (n.link) router.push(n.link);
  }

  async function readAll() {
    setItems((prev) => prev.map((x) => ({ ...x, read: true })));
    setUnread(0);
    await markAllNotificationsRead().catch(() => undefined);
  }

  async function enableDesktop() {
    if (!desktopSupported()) return;
    setPermission(await Notification.requestPermission());
  }

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon-sm" className="relative" aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}>
          {unread ? <BellRing /> : <Bell />}
          {unread > 0 && (
            <span className="absolute -top-0.5 -right-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-primary px-1 text-[10px] font-bold text-primary-foreground tabular-nums">
              {unread > 9 ? "9+" : unread}
            </span>
          )}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-80 p-0">
        <div className="flex items-center justify-between border-b px-3 py-2">
          <p className="text-sm font-semibold">Notifications</p>
          {unread > 0 && <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={() => void readAll()}><CheckCheck />Mark all read</Button>}
        </div>
        {permission === "default" && (
          <button type="button" onClick={() => void enableDesktop()} className="flex w-full items-center gap-2 border-b bg-ai px-3 py-2 text-left text-xs text-ai-foreground hover:brightness-95">
            <BellRing className="size-3.5" aria-hidden />Get desktop alerts for reminders while LifeOS is open
          </button>
        )}
        <ul className="max-h-96 overflow-y-auto" aria-label="Notifications">
          {items.length === 0 && <li className="px-3 py-8 text-center text-sm text-muted-foreground">No notifications yet. Reminders and due tasks appear here.</li>}
          {items.map((n) => (
            <li key={n.id}>
              <button type="button" onClick={() => void open(n)} className={cn("flex w-full gap-2.5 px-3 py-2.5 text-left outline-none transition-colors hover:bg-accent focus-visible:bg-accent", !n.read && "bg-ai/40")}>
                <span className={cn("mt-1 flex size-6 shrink-0 items-center justify-center rounded-full", n.kind === "reminder" ? "bg-gold/20 text-gold-ink" : "bg-info/15 text-info")} aria-hidden>
                  {n.kind === "task_due" ? <ListTodo className="size-3.5" /> : <BellRing className="size-3.5" />}
                </span>
                <span className="min-w-0 flex-1">
                  <span className={cn("block text-sm", !n.read && "font-semibold")}>{n.title}</span>
                  {n.body && <span className="block text-xs text-muted-foreground">{n.body}</span>}
                  <span className="block text-[11px] text-muted-foreground">{relativeTime(n.created_at)}</span>
                </span>
                {!n.read && <span className="mt-2 size-2 shrink-0 rounded-full bg-primary" aria-label="Unread" />}
              </button>
            </li>
          ))}
        </ul>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
