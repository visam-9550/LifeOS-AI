import type { Metadata } from "next";
import { LearningWorkspace } from "@/components/learning/learning-workspace";

export const metadata: Metadata = { title: "Learning · LifeOS AI" };

export default function LearningPage() {
  return <LearningWorkspace />;
}
