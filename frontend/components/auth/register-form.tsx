"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { Check, Loader2, Circle } from "lucide-react";
import { useForm, useWatch } from "react-hook-form";
import { FormField } from "@/components/auth/form-field";
import { PasswordInput } from "@/components/auth/password-input";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { passwordChecks, registerSchema, type RegisterValues } from "@/schemas/auth";
import { ApiError } from "@/services/api-client";
import * as authApi from "@/services/auth";
import { useAuthStore } from "@/stores/auth-store";

const FIELDS = ["full_name", "email", "password", "confirm_password"] as const;

export function RegisterForm() {
  const router = useRouter();
  const setUser = useAuthStore((s) => s.setUser);
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register, handleSubmit, setError, control, formState: { errors, isSubmitting },
  } = useForm<RegisterValues>({ resolver: zodResolver(registerSchema), defaultValues: { full_name: "", email: "", password: "", confirm_password: "" } });
  const password = useWatch({ control, name: "password" });

  async function onSubmit(values: RegisterValues) {
    setFormError(null);
    try {
      const user = await authApi.register({ ...values, full_name: values.full_name.trim(), email: values.email.trim() });
      setUser(user);
      router.replace("/dashboard");
    } catch (e) {
      if (e instanceof ApiError) {
        if (e.code === "email_exists") return setError("email", { message: e.message });
        const mapped = (e.details ?? []).filter((d) => (FIELDS as readonly string[]).includes(d.field));
        mapped.forEach((d) => setError(d.field as (typeof FIELDS)[number], { message: d.message }));
        if (mapped.length) return;
      }
      setFormError(e instanceof Error ? e.message : "Unable to create your account. Please try again.");
    }
  }

  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate className="space-y-4" aria-label="Create account">
      <FormField id="full_name" label="Full name" error={errors.full_name?.message}>
        <Input id="full_name" autoComplete="name" aria-invalid={!!errors.full_name} aria-describedby={errors.full_name ? "full_name-error" : undefined} {...register("full_name")} />
      </FormField>
      <FormField id="email" label="Email" error={errors.email?.message}>
        <Input id="email" type="email" autoComplete="email" placeholder="you@example.com" aria-invalid={!!errors.email} aria-describedby={errors.email ? "email-error" : undefined} {...register("email")} />
      </FormField>
      <FormField
        id="password"
        label="Password"
        error={errors.password?.message}
        hint={
          <ul className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs" aria-label="Password requirements">
            {passwordChecks(password).map((c) => (
              <li key={c.label} className={`flex items-center gap-1.5 ${c.ok ? "text-emerald-600 dark:text-emerald-400" : "text-muted-foreground"}`}>
                {c.ok ? <Check className="size-3" aria-hidden /> : <Circle className="size-3" aria-hidden />}
                {c.label}
              </li>
            ))}
          </ul>
        }
      >
        <PasswordInput id="password" autoComplete="new-password" aria-invalid={!!errors.password} aria-describedby={errors.password ? "password-error" : undefined} {...register("password")} />
      </FormField>
      <FormField id="confirm_password" label="Confirm password" error={errors.confirm_password?.message}>
        <PasswordInput id="confirm_password" autoComplete="new-password" aria-invalid={!!errors.confirm_password} aria-describedby={errors.confirm_password ? "confirm_password-error" : undefined} {...register("confirm_password")} />
      </FormField>
      {formError && <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive">{formError}</p>}
      <Button type="submit" className="w-full" size="lg" disabled={isSubmitting}>
        {isSubmitting && <Loader2 className="animate-spin" />}
        {isSubmitting ? "Creating account…" : "Create account"}
      </Button>
    </form>
  );
}
