import { Suspense } from "react";
import { AppShell } from "@/components/layout/app-shell";

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<div className="h-dvh" aria-busy="true" />}>
      <AppShell>{children}</AppShell>
    </Suspense>
  );
}
