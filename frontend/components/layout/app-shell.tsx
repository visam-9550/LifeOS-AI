"use client";

import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Menu } from "lucide-react";
import { AppSidebar } from "@/components/layout/app-sidebar";
import { Brand } from "@/components/layout/brand";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useSessionBootstrap } from "@/hooks/use-session";

/** Authenticated shell: sidebar (drawer on mobile) + content. The backend enforces real auth. */
export function AppShell({ children }: { children: React.ReactNode }) {
  const { status } = useSessionBootstrap();
  const params = useSearchParams();
  const activeId = params.get("c");
  const [drawerOpen, setDrawerOpen] = useState(false);

  useEffect(() => {
    if (!drawerOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setDrawerOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawerOpen]);

  if (status === "loading") {
    return (
      <div className="flex h-dvh" aria-busy="true" aria-label="Loading your workspace">
        <Skeleton className="hidden h-full w-72 rounded-none md:block" />
        <div className="flex-1 space-y-4 p-8"><Skeleton className="h-8 w-48" /><Skeleton className="h-40 w-full max-w-2xl" /></div>
      </div>
    );
  }
  if (status === "anonymous") {
    return (
      <div className="flex h-dvh flex-col items-center justify-center gap-3 p-6 text-center">
        <p className="font-medium">We couldn’t load your session.</p>
        <Button asChild><a href="/login">Go to sign in</a></Button>
      </div>
    );
  }

  return (
    <div className="flex h-dvh overflow-hidden">
      <aside className="hidden w-72 shrink-0 border-r md:block" aria-label="Sidebar">
        <AppSidebar activeConversationId={activeId} />
      </aside>

      {drawerOpen && (
        <>
          <div className="fixed inset-0 z-40 bg-black/50 md:hidden" onClick={() => setDrawerOpen(false)} aria-hidden />
          <aside
            id="mobile-sidebar"
            aria-label="Sidebar drawer"
            className="fixed inset-y-0 left-0 z-50 w-72 max-w-[85vw] border-r bg-sidebar shadow-xl animate-in slide-in-from-left md:hidden"
          >
            <AppSidebar activeConversationId={activeId} onNavigate={() => setDrawerOpen(false)} />
          </aside>
        </>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 items-center gap-2 border-b px-3 md:hidden">
          <Button variant="ghost" size="icon-sm" aria-label="Open sidebar" aria-controls="mobile-sidebar" aria-expanded={drawerOpen} onClick={() => setDrawerOpen(true)}><Menu /></Button>
          <Brand className="text-sm" />
        </header>
        <main className="min-h-0 flex-1 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}
