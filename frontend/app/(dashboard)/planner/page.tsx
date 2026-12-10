import type { Metadata } from "next";
import { PlannerWorkspace } from "@/components/planner/planner-workspace";

export const metadata: Metadata = { title: "Planner · LifeOS AI" };

export default function PlannerPage() {
  return <PlannerWorkspace />;
}
