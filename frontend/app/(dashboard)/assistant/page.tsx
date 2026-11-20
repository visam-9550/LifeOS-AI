import type { Metadata } from "next";
import { Suspense } from "react";
import { ChatView } from "@/components/assistant/chat-view";

export const metadata: Metadata = { title: "Assistant · LifeOS AI" };

export default function AssistantPage() {
  return (
    // The chat fills the shell's <main>; its own inner region scrolls.
    <div className="h-full">
      <Suspense fallback={null}><ChatView /></Suspense>
    </div>
  );
}
