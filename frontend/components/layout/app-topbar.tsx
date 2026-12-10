"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTheme } from "next-themes";
import { ChevronRight, LogOut, Menu, Monitor, Moon, Settings, Sun } from "lucide-react";
import { navItemFor } from "@/components/layout/nav-items";
import { NotificationBell } from "@/components/layout/notification-bell";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { useLogout, useUpdateProfile } from "@/hooks/use-session";
import { useAuthStore } from "@/stores/auth-store";
import type { Theme } from "@/types";

const THEME_ICON = { light: Sun, dark: Moon, system: Monitor } as const;
const NEXT_THEME: Record<Theme, Theme> = { light: "dark", dark: "system", system: "light" };

/** Light -> dark -> system. Applied at once, then saved to the profile (the same preference Settings edits), so it follows the user across devices. */
function ThemeToggle() {
  const { theme, setTheme } = useTheme();
  const update = useUpdateProfile();
  const current = ((theme ?? "system") as Theme);
  const next = NEXT_THEME[current] ?? "light";
  const Icon = THEME_ICON[current] ?? Monitor;
  return (
    <Button variant="ghost" size="icon-sm" title={`Theme: ${current} (switch to ${next})`} aria-label={`Theme: ${current}. Switch to ${next}`}
            onClick={() => { setTheme(next); void update({ preferences: { theme: next } }); }}>
      <Icon suppressHydrationWarning />
    </Button>
  );
}

function UserMenu() {
  const user = useAuthStore((s) => s.user);
  const logout = useLogout();
  const initials = (user?.full_name ?? "?").split(" ").map((p) => p[0]).slice(0, 2).join("").toUpperCase();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button type="button" aria-label="Account menu" className="flex items-center gap-2 rounded-full p-0.5 pr-1 outline-none transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring sm:pr-2.5">
          <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-charcoal text-xs font-semibold text-[#e9c779] ring-1 ring-gold/40" aria-hidden>{initials}</span>
          <span className="hidden max-w-36 truncate text-sm font-medium sm:block">{user?.full_name.split(" ")[0] ?? ""}</span>
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-60">
        <DropdownMenuLabel className="space-y-0.5 py-2">
          <span className="block truncate text-sm font-medium text-foreground">{user?.full_name ?? "Loading…"}</span>
          <span className="block truncate text-xs font-normal">{user?.email}</span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild><Link href="/settings"><Settings />Settings</Link></DropdownMenuItem>
        <DropdownMenuItem onSelect={() => void logout()}><LogOut />Log out</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** White bar above every page: menu button (mobile), breadcrumb, theme switch and the account menu. */
export function AppTopbar({ drawerOpen, onOpenDrawer }: { drawerOpen: boolean; onOpenDrawer: () => void }) {
  const pathname = usePathname() ?? "";
  const item = navItemFor(pathname);
  return (
    <header className="flex h-14 shrink-0 items-center gap-2 border-b bg-card px-3 sm:px-5">
      <Button variant="ghost" size="icon-sm" className="md:hidden" aria-label="Open sidebar" aria-controls="mobile-sidebar" aria-expanded={drawerOpen} onClick={onOpenDrawer}><Menu /></Button>
      <nav aria-label="Breadcrumb" className="min-w-0 flex-1">
        <ol className="flex min-w-0 items-center gap-1.5 text-sm">
          <li className="hidden text-muted-foreground sm:block"><Link href="/dashboard" className="rounded hover:text-foreground">LifeOS AI</Link></li>
          {item && <li aria-hidden className="hidden text-muted-foreground/60 sm:block"><ChevronRight className="size-3.5" /></li>}
          {item && (
            <li className="flex min-w-0 items-baseline gap-2" aria-current="page">
              <span className="truncate font-medium">{item.label}</span>
              <span className="hidden truncate text-xs text-muted-foreground lg:inline">{item.hint}</span>
            </li>
          )}
        </ol>
      </nav>
      <NotificationBell />
      <ThemeToggle />
      <UserMenu />
    </header>
  );
}
