"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { GraduationCap, LayoutDashboard, LogOut, Mail, Plus, Settings, Wallet } from "lucide-react";
import { ConversationList } from "@/components/assistant/conversation-list";
import { Brand } from "@/components/layout/brand";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { useLogout } from "@/hooks/use-session";
import { useAuthStore } from "@/stores/auth-store";
import { useChatStore } from "@/stores/chat-store";

interface Props {
  activeConversationId: string | null;
  onNavigate?: () => void;
}

export function AppSidebar({ activeConversationId, onNavigate }: Props) {
  const router = useRouter();
  const user = useAuthStore((s) => s.user);
  const logout = useLogout();

  function newChat() {
    useChatStore.getState().reset();
    router.push("/assistant");
    onNavigate?.();
  }

  const initials = (user?.full_name ?? "?").split(" ").map((p) => p[0]).slice(0, 2).join("").toUpperCase();

  return (
    <div className="flex h-full flex-col gap-3 bg-sidebar py-3">
      <div className="px-4 pt-1"><Link href="/dashboard" onClick={onNavigate} aria-label="LifeOS AI home"><Brand /></Link></div>
      <div className="px-3">
        <Button onClick={newChat} className="w-full justify-start"><Plus />New chat</Button>
      </div>
      <ConversationList activeId={activeConversationId} onNavigate={onNavigate} />
      <Separator />
      <div className="space-y-0.5 px-2">
        <Button asChild variant="ghost" className="w-full justify-start"><Link href="/dashboard" onClick={onNavigate}><LayoutDashboard />Dashboard</Link></Button>
        <Button asChild variant="ghost" className="w-full justify-start"><Link href="/finance" onClick={onNavigate}><Wallet />Finance</Link></Button>
        <Button asChild variant="ghost" className="w-full justify-start"><Link href="/learning" onClick={onNavigate}><GraduationCap />Learning</Link></Button>
        <Button asChild variant="ghost" className="w-full justify-start"><Link href="/email" onClick={onNavigate}><Mail />Email</Link></Button>
        <Button asChild variant="ghost" className="w-full justify-start"><Link href="/settings" onClick={onNavigate}><Settings />Settings</Link></Button>
      </div>
      <div className="flex items-center gap-2 px-3">
        <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-accent text-xs font-semibold text-accent-foreground" aria-hidden>{initials}</span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium">{user?.full_name ?? "Loading…"}</p>
          <p className="truncate text-xs text-muted-foreground">{user?.email}</p>
        </div>
        <Button variant="ghost" size="icon-sm" onClick={() => void logout()} aria-label="Log out"><LogOut /></Button>
      </div>
    </div>
  );
}
