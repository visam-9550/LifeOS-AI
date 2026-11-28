import type { Metadata } from "next";
import Link from "next/link";
import { AuthShell } from "@/components/auth/auth-shell";
import { RegisterForm } from "@/components/auth/register-form";

export const metadata: Metadata = { title: "Create account · LifeOS AI" };

export default function RegisterPage() {
  return (
    <AuthShell
      title="Create your workspace"
      subtitle="Start organising your life with an AI assistant."
      footer={<>Already have an account? <Link href="/login" className="font-medium text-gold-ink hover:underline">Sign in</Link></>}
    >
      <RegisterForm />
    </AuthShell>
  );
}
