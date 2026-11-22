"use client";

import { useState } from "react";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import { SelectField, TextField } from "@/components/finance/fields";
import { SectionCard, errorMessage } from "@/components/finance/ui-states";
import { Button } from "@/components/ui/button";
import { splitList } from "@/lib/learning-format";
import { isLevel, parseSkills } from "@/lib/learning-profile-input";
import { createProfile } from "@/services/learning";

export const LEVEL_OPTIONS = [{ value: "", label: "Not set" }, { value: "beginner", label: "Beginner" }, { value: "intermediate", label: "Intermediate" }, { value: "advanced", label: "Advanced" }];

/** Shown while GET /profile answers 404 learning_profile_not_found. */
export function ProfileSetup({ onCreated }: { onCreated: () => void }) {
  const [experience, setExperience] = useState("");
  const [roles, setRoles] = useState("");
  const [skills, setSkills] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const parsed = parseSkills(skills);
    if (parsed.errors.length) return setError(parsed.errors[0]);
    setSaving(true);
    setError(null);
    try {
      await createProfile({ ...(isLevel(experience) ? { experience_level: experience } : {}), target_roles: splitList(roles), skills: parsed.skills });
      toast.success("Profile created");
      onCreated();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <SectionCard title="Set up your learning profile" description="You don't have a learning profile yet. Everything here is optional and stays self-reported until assessments verify it.">
      <form onSubmit={submit} className="grid max-w-xl gap-4" noValidate>
        <SelectField id="setup-exp" label="Experience level" options={LEVEL_OPTIONS} value={experience} onChange={(e) => setExperience(e.target.value)} />
        <TextField id="setup-roles" label="Target roles" hint="Separate with commas, e.g. Backend developer, Data engineer." value={roles} onChange={(e) => setRoles(e.target.value)} />
        <TextField id="setup-skills" label="First skills" hint="Separate with commas. Add a level only if you want to: Python: intermediate, SQL." value={skills} onChange={(e) => setSkills(e.target.value)} />
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        <div><Button type="submit" disabled={saving}>{saving && <Loader2 className="animate-spin" />}Create profile</Button></div>
      </form>
    </SectionCard>
  );
}
