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
import { useLogout, useUpdateProfile } from "@/hooks/use-session";
import { cn } from "@/lib/utils";
import { profileSchema, type ProfileValues } from "@/schemas/chat";
import { browserTimeZone } from "@/services/auth";
import { useAuthStore } from "@/stores/auth-store";
import type { Theme } from "@/types";

const THEMES: { value: Theme; label: string; icon: typeof Sun }[] = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
  { value: "system", label: "System", icon: Monitor },
];

function allTimeZones(current: string): string[] {
  let zones: string[] = [];
  try {
    zones = (Intl as unknown as { supportedValuesOf?: (k: string) => string[] }).supportedValuesOf?.("timeZone") ?? [];
  } catch {
    zones = [];
  }
  const browser = browserTimeZone();
  return Array.from(new Set(["UTC", current, ...(browser ? [browser] : []), ...zones])).sort((a, b) => (a === "UTC" ? -1 : b === "UTC" ? 1 : a.localeCompare(b)));
}

function TimeZoneSetting({ value, onChange }: { value: string; onChange: (tz: string) => void }) {
  const browser = browserTimeZone();
  return (
    <div className="flex flex-wrap items-end gap-2">
      <div className="grid gap-1.5">
        <Label htmlFor="settings-timezone">Time zone</Label>
        <select id="settings-timezone" value={value} onChange={(e) => onChange(e.target.value)}
                className="h-9 min-w-64 rounded-lg border border-input bg-card px-2 text-sm shadow-xs">
          {allTimeZones(value).map((z) => <option key={z} value={z}>{z.replaceAll("_", " ")}</option>)}
        </select>
      </div>
      {browser && browser !== value && <Button type="button" variant="secondary" size="sm" onClick={() => onChange(browser)}>Use this device&apos;s ({browser})</Button>}
    </div>
  );
}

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
        <h1 className="page-title">Settings</h1>
        <p className="text-sm text-muted-foreground">Manage your profile, time zone and how the app looks.</p>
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
              className={cn("flex flex-col items-center gap-1.5 rounded-xl border p-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring bg-card shadow-xs", prefs.theme === value ? "border-primary bg-accent text-accent-foreground" : "hover:bg-accent/50")}
            >
              <Icon className="size-5" aria-hidden />{label}
            </button>
          ))}
        </div>
      </section>

      <Separator />

      <section aria-labelledby="time-heading" className="space-y-3">
        <h2 id="time-heading" className="font-semibold">Time zone and working hours</h2>
        <p className="text-sm text-muted-foreground">Reminders, due dates, your day plan, finance periods and calendar times all use this time zone.</p>
        <TimeZoneSetting value={prefs.timezone} onChange={(timezone) => void update({ preferences: { timezone } }).then((ok) => ok && toast.success(`Time zone set to ${timezone}`))} />
        <div className="grid grid-cols-2 gap-3 sm:max-w-sm">
          <div className="grid gap-1.5">
            <Label htmlFor="settings-day-start">Day starts</Label>
            <Input id="settings-day-start" type="time" defaultValue={prefs.planner_day_start ?? "09:00"}
                   onBlur={(e) => e.target.value && e.target.value !== prefs.planner_day_start && void update({ preferences: { planner_day_start: e.target.value } })} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="settings-day-end">Day ends</Label>
            <Input id="settings-day-end" type="time" defaultValue={prefs.planner_day_end ?? "18:00"}
                   onBlur={(e) => e.target.value && e.target.value !== prefs.planner_day_end && void update({ preferences: { planner_day_end: e.target.value } })} />
          </div>
        </div>
        <p className="text-xs text-muted-foreground">“Plan my day” fills these hours.</p>
      </section>

      <Separator />

      <Button variant="outline" onClick={() => void logout()}><LogOut />Log out</Button>
    </div>
  );
}
