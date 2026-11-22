"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { EmptyState, ErrorState, LoadingBlock, SectionCard } from "@/components/finance/ui-states";
import { LessonView } from "@/components/learning/roadmaps-lesson-view";
import { RoadmapsBuilder } from "@/components/learning/roadmaps-builder";
import { RoadmapView } from "@/components/learning/roadmaps-view";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useAsync } from "@/hooks/use-async";
import { learningHref, levelLabel, roadmapOfLesson } from "@/lib/learning-format";
import { listRoadmaps } from "@/services/learning";

/** The URL is the source of truth: `?tab=roadmaps&roadmap=<id>` and `&lesson=<roadmapId:lessonId>` deep-link into the viewers. */
export function RoadmapsTab() {
  const router = useRouter();
  const params = useSearchParams();
  const lessonId = params.get("lesson");
  const roadmapId = params.get("roadmap") || (lessonId ? roadmapOfLesson(lessonId) : "");
  const go = (tab: string, p?: Record<string, string | null>) => router.replace(learningHref(tab, p), { scroll: false });

  if (lessonId) return <LessonView lessonId={lessonId} onBack={() => go("roadmaps", { roadmap: roadmapId })} />;
  if (roadmapId) return <RoadmapView id={roadmapId} onBack={() => go("roadmaps")} onOpenLesson={(l) => go("roadmaps", { lesson: l })} />;
  return <RoadmapList onOpen={(id) => go("roadmaps", { roadmap: id })} onOpenProfile={() => go("profile")} />;
}

function RoadmapList({ onOpen, onOpenProfile }: { onOpen: (id: string) => void; onOpenProfile: () => void }) {
  const list = useAsync((s) => listRoadmaps(undefined, s), []);
  const items = list.data?.items ?? [];
  return (
    <div className="space-y-6">
      <RoadmapsBuilder onCreated={onOpen} onOpenProfile={onOpenProfile} />
      <SectionCard title="Your roadmaps" description="Each build of a goal's roadmap is a version. Only the newest version can be changed.">
        {list.error && <ErrorState error={list.error} onRetry={list.reload} />}
        {!list.data && list.loading && <LoadingBlock lines={2} label="Loading roadmaps" />}
        {list.data && items.length === 0 && <EmptyState title="No roadmaps yet" hint="Build your first roadmap above." />}
        <ul className="divide-y">
          {items.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center gap-3 py-3 text-sm">
              <div className="min-w-48 flex-1">
                <p className="font-medium">{r.topic}</p>
                <p className="text-xs text-muted-foreground">Version {r.version} · {levelLabel(r.level)} · {r.percent}% complete</p>
              </div>
              <Badge variant={r.status === "active" ? "secondary" : "outline"}>{r.status === "superseded" ? "superseded (read-only)" : r.status}</Badge>
              <Button size="sm" variant="outline" aria-label={`Open ${r.topic} version ${r.version}`} onClick={() => onOpen(r.id)}>Open</Button>
            </li>
          ))}
        </ul>
      </SectionCard>
    </div>
  );
}
