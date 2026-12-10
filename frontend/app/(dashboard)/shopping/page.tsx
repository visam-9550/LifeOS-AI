import type { Metadata } from "next";
import { ShoppingWorkspace } from "@/components/shopping/shopping-workspace";

export const metadata: Metadata = { title: "Shopping · LifeOS AI" };

export default function ShoppingPage() {
  return <ShoppingWorkspace />;
}
