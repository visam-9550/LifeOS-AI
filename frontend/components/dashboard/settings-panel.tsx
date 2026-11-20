"use client";

import { useEffect, useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { LogOut, Loader2, Monitor, Moon, Sun } from "lucide-react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { Switch } from "@/components/ui/switch";
import { useLogout, useUpdateProfile } from "@/hooks/use-session";
import { cn } from "@/lib/utils";
import { profileSchema, type ProfileValues } from "@/schemas/chat";
import { useAuthStore } from "@/stores/auth-store";
import type { Theme } from "@/types";

const THEMES: { value: Theme; label: string; icon: typeof Sun }[] = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
  { value: "system", label: "System", icon: Monitor },
];

export function SettingsPanel() {
  const user = useAuthStore((s) => s.user);
  const update = useUpdateProfile();
  const logout = useLogout();
  const [saving, setSaving] = useState(false);
  const { register, handleSubmit, reset, formState: { errors, isDirty } } = useForm<ProfileValues>({
    resolver: zodResolver(profileSchema),
    defaultValues: { full_name: user?.full_name ?? "" },
  });

  useEffect(() => {
    if (user) reset({ full_name: user.full_name });
  }, [user?.full_name, reset]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!user) return null;
  const prefs = user.preferences;

  async function saveProfile(values: ProfileValues) {
    setSaving(true);
    if (await update({ full_name: values.full_name })) toast.success("Profile updated");
    setSaving(false);
  }

  return (
    <div className="mx-auto max-w-2xl space-y-8 p-6 sm:p-10">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
        <p className="text-sm text-muted-foreground">Manage your profile and how the assistant looks and behaves.</p>
      </header>

      <section aria-labelledby="profile-heading" className="space-y-4">
        <h2 id="profile-heading" className="font-semibold">Profile</h2>
        <form onSubmit={handleSubmit(saveProfile)} className="space-y-4" noValidate>
          <div className="grid gap-2">
            <Label htmlFor="settings-name">Full name</Label>
            <Input id="settings-name" aria-invalid={!!errors.full_name} {...register("full_name")} />
            {errors.full_name && <p role="alert" className="text-sm text-destructive">{errors.full_name.message}</p>}
          </div>
          <div className="grid gap-2">
            <Label htmlFor="settings-email">Email</Label>
            <Input id="settings-email" value={user.email} readOnly disabled />
          </div>
          <Button type="submit" disabled={!isDirty || saving}>{saving && <Loader2 className="animate-spin" />}Save changes</Button>
        </form>
      </section>

      <Separator />

      <section aria-labelledby="appearance-heading" className="space-y-3">
        <h2 id="appearance-heading" className="font-semibold">Appearance</h2>
        <div role="radiogroup" aria-label="Theme" className="grid grid-cols-3 gap-2">
          {THEMES.map(({ value, label, icon: Icon }) => (
            <button
              key={value}
              type="button"
              role="radio"
              aria-checked={prefs.theme === value}
              onClick={() => void update({ preferences: { theme: value } })}
              className={cn("flex flex-col items-center gap-1.5 rounded-xl border p-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring", prefs.theme === value ? "border-primary bg-accent text-accent-foreground" : "hover:bg-accent/50")}
            >
              <Icon className="size-5" aria-hidden />{label}
            </button>
          ))}
        </div>
      </section>

      <Separator />

      <section aria-labelledby="assistant-heading" className="space-y-4">
        <h2 id="assistant-heading" className="font-semibold">Assistant</h2>
        <PreferenceRow
          id="pref-confidence"
          label="Show confidence estimate"
          description="Adds the model’s self-reported confidence to the AI Analysis. It is an estimate, not a calibrated probability."
          checked={prefs.show_confidence}
          onChange={(v) => void update({ preferences: { show_confidence: v } })}
        />
        <PreferenceRow
          id="pref-expand"
          label="Expand AI Analysis by default"
          description="Open the intent details automatically under each assistant reply."
          checked={prefs.expand_analysis}
          onChange={(v) => void update({ preferences: { expand_analysis: v } })}
        />
      </section>

      <Separator />

      <Button variant="outline" onClick={() => void logout()}><LogOut />Log out</Button>
    </div>
  );
}

function PreferenceRow({ id, label, description, checked, onChange }: { id: string; label: string; description: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className="flex items-start justify-between gap-4">
      <div className="space-y-1">
        <Label htmlFor={id}>{label}</Label>
        <p id={`${id}-desc`} className="text-sm text-muted-foreground">{description}</p>
      </div>
      <Switch id={id} checked={checked} onCheckedChange={onChange} aria-describedby={`${id}-desc`} />
    </div>
  );
}
