import type { Metadata } from "next";
import { EmailWorkspace } from "@/components/email/email-workspace";

export const metadata: Metadata = { title: "Email · LifeOS AI" };

export default function EmailPage() {
  return <EmailWorkspace />;
}
