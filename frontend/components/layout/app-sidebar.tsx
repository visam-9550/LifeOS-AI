"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Plus } from "lucide-react";
import { ConversationList } from "@/components/assistant/conversation-list";
import { Brand } from "@/components/layout/brand";
import { NAV_ITEMS, SETTINGS_ITEM, type NavItem } from "@/components/layout/nav-items";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useChatStore } from "@/stores/chat-store";

interface Props {
  activeConversationId: string | null;
  onNavigate?: () => void;
}

function NavLink({ item, active, onNavigate }: { item: NavItem; active: boolean; onNavigate?: () => void }) {
  const Icon = item.icon;
  return (
    <Link
      href={item.href}
      onClick={onNavigate}
      aria-current={active ? "page" : undefined}
      className={cn(
        "group relative flex h-9 items-center gap-3 rounded-lg px-3 text-sm font-medium outline-none transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-[#d4a84f]/60",
        active ? "bg-[#27272a] text-[#e9c779]" : "text-[#a1a1aa] hover:bg-[#1c1c1f] hover:text-[#fafaf9]",
      )}
    >
      <span aria-hidden className={cn("absolute top-1.5 bottom-1.5 left-0 w-[3px] rounded-r-full bg-[#d4a84f] transition-opacity", active ? "opacity-100" : "opacity-0")} />
      <Icon className={cn("size-4 shrink-0", active ? "text-[#d4a84f]" : "text-[#71717a] group-hover:text-[#d4d4d8]")} aria-hidden />
      {item.label}
    </Link>
  );
}

/** Always deep charcoal (both themes): `sidebar-scope` swaps the colour tokens for everything inside, including the conversation list. */
export function AppSidebar({ activeConversationId, onNavigate }: Props) {
  const router = useRouter();
  const pathname = usePathname() ?? "";
  const isActive = (href: string) => pathname === href || pathname.startsWith(`${href}/`);

  function newChat() {
    useChatStore.getState().reset();
    router.push("/assistant");
    onNavigate?.();
  }

  return (
    <div className="sidebar-scope dark flex h-full flex-col gap-4 py-4">
      <div className="px-4"><Link href="/dashboard" onClick={onNavigate} aria-label="LifeOS AI home" className="inline-block rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-[#d4a84f]/60"><Brand /></Link></div>

      <div className="px-3">
        <Button onClick={newChat} className="w-full justify-start"><Plus />New chat</Button>
      </div>

      <nav aria-label="Main" className="space-y-0.5 px-3">
        <p className="px-3 pb-1.5 text-[11px] font-semibold tracking-wider text-[#71717a] uppercase">Workspace</p>
        {NAV_ITEMS.map((item) => <NavLink key={item.href} item={item} active={isActive(item.href)} onNavigate={onNavigate} />)}
      </nav>

      <div className="flex min-h-0 flex-1 flex-col gap-1.5">
        <p className="px-6 text-[11px] font-semibold tracking-wider text-[#71717a] uppercase">Conversations</p>
        <ConversationList activeId={activeConversationId} onNavigate={onNavigate} />
      </div>

      <div className="border-t border-[#27272a] px-3 pt-3">
        <NavLink item={SETTINGS_ITEM} active={isActive(SETTINGS_ITEM.href)} onNavigate={onNavigate} />
      </div>
    </div>
  );
}
