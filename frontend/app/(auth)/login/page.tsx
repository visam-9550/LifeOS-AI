import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { AuthShell } from "@/components/auth/auth-shell";
import { LoginForm } from "@/components/auth/login-form";

export const metadata: Metadata = { title: "Sign in · LifeOS AI" };

export default function LoginPage() {
  return (
    <AuthShell
      title="Welcome back"
      subtitle="Sign in to continue to your assistant."
      footer={<>New to LifeOS AI? <Link href="/register" className="font-medium text-gold-ink hover:underline">Create an account</Link></>}
    >
      <Suspense fallback={null}><LoginForm /></Suspense>
    </AuthShell>
  );
}
