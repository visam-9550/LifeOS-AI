"use client";

import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { EmptyState, ErrorState, LoadingBlock, Notes, SectionCard, errorMessage } from "@/components/finance/ui-states";
import { GapBars } from "@/components/learning/overview-gap-bars";
import { ProfileDetails } from "@/components/learning/profile-details";
import { ProfileGoals } from "@/components/learning/profile-goals";
import { ProfileSetup } from "@/components/learning/profile-setup";
import { ProfileSkills } from "@/components/learning/profile-skills";
import { Button } from "@/components/ui/button";
import { useAsync } from "@/hooks/use-async";
import { learningHref } from "@/lib/learning-format";
import { ApiError } from "@/services/api-client";
import { getProfile, patchProfile } from "@/services/learning";
import type { ProfilePatch } from "@/types/learning";

export function ProfileTab() {
  const router = useRouter();
  const profile = useAsync((s) => getProfile(s), []);
  const missing = profile.error instanceof ApiError && profile.error.status === 404;

  async function save(patch: ProfilePatch, message: string): Promise<boolean> {
    try {
      await patchProfile(patch);
      toast.success(message);
      profile.reload();
      return true;
    } catch (e) {
      toast.error(errorMessage(e));
      return false;
    }
  }

  return (
    <div className="space-y-6">
      {profile.error && !missing && <ErrorState error={profile.error} onRetry={profile.reload} />}
      {!profile.data && !profile.error && <LoadingBlock lines={3} label="Loading your profile" />}
      {missing && <ProfileSetup onCreated={profile.reload} />}
      {profile.data && (
        <>
          <Notes notes={[profile.data.note]} />
          <ProfileSkills skills={profile.data.skills} save={save} />
          <SectionCard title="Knowledge gaps" description="Topics where assessment results are weakest. A weak signal means fewer than two pieces of evidence.">
            {profile.data.knowledge_gaps.length === 0 ? (
              <EmptyState title="No knowledge gaps recorded" hint="Gaps appear after you submit an assessment." action={<Button size="sm" onClick={() => router.replace(learningHref("assessments"), { scroll: false })}>Take an assessment</Button>} />
            ) : (
              <GapBars gaps={profile.data.knowledge_gaps}
                       action={(g) => <Button size="sm" variant="outline" aria-label={`Assess ${g.skill}`} onClick={() => router.replace(learningHref("assessments", { skill: g.skill }), { scroll: false })}>Assess {g.skill}</Button>} />
            )}
          </SectionCard>
          <ProfileDetails profile={profile.data} save={save} />
        </>
      )}
      {(profile.data || missing) && <ProfileGoals />}
    </div>
  );
}
