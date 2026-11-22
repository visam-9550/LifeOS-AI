"use client";

import { useState } from "react";
import { toast } from "sonner";
import { SelectField } from "@/components/finance/fields";
import { EmptyState, ErrorState, LoadingBlock, SectionCard, Spinner, errorMessage } from "@/components/finance/ui-states";
import { LEVEL_OPTIONS } from "@/components/learning/profile-setup";
import { Button } from "@/components/ui/button";
import { useAsync } from "@/hooks/use-async";
import { isLevel } from "@/lib/learning-profile-input";
import { createRoadmap, listGoals } from "@/services/learning";

/** Roadmap builder: pick a goal (and optionally a level). Calls the model, so it shows a spinner and a retryable error. */
export function RoadmapsBuilder({ onCreated, onOpenProfile }: { onCreated: (roadmapId: string) => void; onOpenProfile: () => void }) {
  const goals = useAsync((s) => listGoals(s), []);
  const [goalId, setGoalId] = useState("");
  const [level, setLevel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const active = (goals.data?.items ?? []).filter((g) => g.status === "active");
  const selected = goalId || active[0]?.id || "";

  async function build() {
    if (!selected) return;
    setBusy(true);
    setError(null);
    try {
      const roadmap = await createRoadmap(selected, isLevel(level) ? level : undefined);
      toast.success(`Roadmap version ${roadmap.version} created`);
      onCreated(roadmap.id);
    } catch (e) {
      setError(errorMessage(e));
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SectionCard title="Build a roadmap" description="A new roadmap for a goal is a new version; older versions are kept. This is AI-generated and can take up to a minute.">
      {goals.error && <ErrorState error={goals.error} onRetry={goals.reload} />}
      {!goals.data && goals.loading && <LoadingBlock lines={1} label="Loading goals" />}
      {goals.data && active.length === 0 && <EmptyState title="No active goals" hint="Create a learning goal first, then build a roadmap for it." action={<Button size="sm" onClick={onOpenProfile}>Go to Profile &amp; goals</Button>} />}
      {active.length > 0 && (
        <div className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <SelectField id="rb-goal" label="Goal" options={active.map((g) => ({ value: g.id, label: g.topic }))} value={selected} onChange={(e) => setGoalId(e.target.value)} disabled={busy} />
            <SelectField id="rb-level" label="Level (optional)" options={[{ value: "", label: "Use the goal's level" }, ...LEVEL_OPTIONS.slice(1)]} value={level} onChange={(e) => setLevel(e.target.value)} disabled={busy} />
          </div>
          {error && <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm"><p className="flex-1">{error}</p><Button size="sm" variant="outline" onClick={() => void build()} disabled={busy}>Try again</Button></div>}
          <div className="flex items-center gap-3">
            <Button onClick={() => void build()} disabled={busy}>Build roadmap</Button>
            {busy && <Spinner label="Generating your roadmap" />}
          </div>
        </div>
      )}
    </SectionCard>
  );
}
