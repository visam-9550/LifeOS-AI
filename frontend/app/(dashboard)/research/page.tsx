import type { Metadata } from "next";
import { ResearchWorkspace } from "@/components/research/research-workspace";

export const metadata: Metadata = { title: "Research · LifeOS AI" };

export default function ResearchPage() {
  return <ResearchWorkspace />;
}
