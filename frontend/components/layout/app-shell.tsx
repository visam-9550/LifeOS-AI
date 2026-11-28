"use client";

import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { AppSidebar } from "@/components/layout/app-sidebar";
import { AppTopbar } from "@/components/layout/app-topbar";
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
        <div className="hidden h-full w-[250px] bg-sidebar md:block" />
        <div className="flex-1 space-y-4 p-8"><Skeleton className="h-8 w-48" /><Skeleton className="h-40 w-full max-w-2xl" /></div>
      </div>
    );
  }
  if (status === "anonymous") {
    return (
      <div className="flex h-dvh flex-col items-center justify-center gap-3 bg-background p-6 text-center">
        <p className="font-medium">We couldn’t load your session.</p>
        <Button asChild><a href="/login">Go to sign in</a></Button>
      </div>
    );
  }

  return (
    <div className="flex h-dvh overflow-hidden bg-background">
      <aside className="hidden w-[250px] shrink-0 md:block" aria-label="Sidebar">
        <AppSidebar activeConversationId={activeId} />
      </aside>

      {drawerOpen && (
        <>
          <div className="fixed inset-0 z-40 bg-charcoal/50 backdrop-blur-[2px] animate-in fade-in-0 md:hidden" onClick={() => setDrawerOpen(false)} aria-hidden />
          <aside
            id="mobile-sidebar"
            aria-label="Sidebar drawer"
            className="fixed inset-y-0 left-0 z-50 w-[270px] max-w-[85vw] shadow-2xl animate-in slide-in-from-left duration-200 md:hidden"
          >
            <AppSidebar activeConversationId={activeId} onNavigate={() => setDrawerOpen(false)} />
          </aside>
        </>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <AppTopbar drawerOpen={drawerOpen} onOpenDrawer={() => setDrawerOpen(true)} />
        <main className="min-h-0 flex-1 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}
