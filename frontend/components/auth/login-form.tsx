"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useForm } from "react-hook-form";
import { FormField } from "@/components/auth/form-field";
import { PasswordInput } from "@/components/auth/password-input";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { loginSchema, type LoginValues } from "@/schemas/auth";
import { ApiError } from "@/services/api-client";
import * as authApi from "@/services/auth";
import { useAuthStore } from "@/stores/auth-store";

export function LoginForm() {
  const router = useRouter();
  const expired = useSearchParams().get("expired") === "1";
  const setUser = useAuthStore((s) => s.setUser);
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register, handleSubmit, setError, formState: { errors, isSubmitting },
  } = useForm<LoginValues>({ resolver: zodResolver(loginSchema), defaultValues: { email: "", password: "", remember_me: false } });

  async function onSubmit(values: LoginValues) {
    setFormError(null);
    try {
      const user = await authApi.login({ ...values, email: values.email.trim() });
      setUser(user);
      router.replace("/dashboard");
    } catch (e) {
      if (e instanceof ApiError && e.details?.length) {
        for (const d of e.details) if (d.field === "email" || d.field === "password") setError(d.field, { message: d.message });
      }
      setFormError(e instanceof Error ? e.message : "Unable to sign in. Please try again.");
    }
  }

  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate className="space-y-4" aria-label="Sign in">
      {expired && (
        <p role="status" className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-sm">Your session has expired. Please sign in again.</p>
      )}
      <FormField id="email" label="Email" error={errors.email?.message}>
        <Input id="email" type="email" autoComplete="email" placeholder="you@example.com" aria-invalid={!!errors.email} aria-describedby={errors.email ? "email-error" : undefined} {...register("email")} />
      </FormField>
      <FormField id="password" label="Password" error={errors.password?.message}>
        <PasswordInput id="password" autoComplete="current-password" aria-invalid={!!errors.password} aria-describedby={errors.password ? "password-error" : undefined} {...register("password")} />
      </FormField>
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <input id="remember_me" type="checkbox" className="size-4 rounded border-input accent-primary" {...register("remember_me")} />
          <Label htmlFor="remember_me" className="font-normal">Remember me</Label>
        </div>
        <Link href="/forgot-password" className="text-sm text-gold-ink hover:underline">Forgot password?</Link>
      </div>
      {formError && <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive">{formError}</p>}
      <Button type="submit" className="w-full" size="lg" disabled={isSubmitting}>
        {isSubmitting && <Loader2 className="animate-spin" />}
        {isSubmitting ? "Signing in…" : "Sign in"}
      </Button>
    </form>
  );
}
