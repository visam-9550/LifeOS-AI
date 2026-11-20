import type { Metadata } from "next";
import { SettingsPanel } from "@/components/dashboard/settings-panel";

export const metadata: Metadata = { title: "Settings · LifeOS AI" };

export default function SettingsPage() {
  return <SettingsPanel />;
}
