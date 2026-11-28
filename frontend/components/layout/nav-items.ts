import { GraduationCap, LayoutDashboard, Mail, MessageSquare, Settings, Wallet, type LucideIcon } from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  /** One line shown under the page name in the top bar. */
  hint: string;
}

/** The app's sections, in sidebar order. The top bar's breadcrumb reads the same list. */
export const NAV_ITEMS: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard, hint: "Your day at a glance" },
  { href: "/assistant", label: "Assistant", icon: MessageSquare, hint: "Ask anything in plain language" },
  { href: "/finance", label: "Finance", icon: Wallet, hint: "Spending, budgets and savings" },
  { href: "/learning", label: "Learning", icon: GraduationCap, hint: "Skills, roadmaps and practice" },
  { href: "/email", label: "Email", icon: Mail, hint: "Mail, action items and AI replies" },
];

export const SETTINGS_ITEM: NavItem = { href: "/settings", label: "Settings", icon: Settings, hint: "Profile and preferences" };

export function navItemFor(pathname: string): NavItem | undefined {
  return [...NAV_ITEMS, SETTINGS_ITEM].find((i) => pathname === i.href || pathname.startsWith(`${i.href}/`));
}
