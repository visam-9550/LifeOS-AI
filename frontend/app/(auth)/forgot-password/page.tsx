import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft, Info } from "lucide-react";
import { AuthShell } from "@/components/auth/auth-shell";
import { Button } from "@/components/ui/button";

export const metadata: Metadata = { title: "Reset password · LifeOS AI" };

export default function ForgotPasswordPage() {
  return (
    <AuthShell title="Reset your password">
      <div role="note" className="flex gap-3 rounded-xl border bg-muted/50 p-4 text-sm">
        <Info className="mt-0.5 size-4 shrink-0 text-gold-ink" aria-hidden />
        <p>
          Self-service password reset isn’t available yet — it needs email delivery, which isn’t part of this
          release. No email will be sent. If you’re locked out, please contact your workspace administrator.
        </p>
      </div>
      <Button asChild variant="outline" className="w-full"><Link href="/login"><ArrowLeft />Back to sign in</Link></Button>
    </AuthShell>
  );
}
