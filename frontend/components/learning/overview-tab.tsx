"use client";

import { ArrowRight, BookOpen, Lightbulb } from "lucide-react";
import { useRouter } from "next/navigation";
import { Meter } from "@/components/finance/charts/meter";
import { EmptyState, ErrorState, LoadingBlock, Notes, SectionCard } from "@/components/finance/ui-states";
import { GapBars } from "@/components/learning/overview-gap-bars";
import { SkillSplit } from "@/components/learning/overview-skill-split";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useAsync } from "@/hooks/use-async";
import { activityLabel, dateTimeLabel, learningHref, levelLabel } from "@/lib/learning-format";
import { ApiError } from "@/services/api-client";
import { getOverview, getRecommendation } from "@/services/learning";
import type { Overview, Recommendation } from "@/types/learning";

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-xl border bg-card p-4 shadow-xs">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-2xl font-semibold tabular-nums">{value}</dd>
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function OverviewTab() {
  const router = useRouter();
  const overview = useAsync((s) => getOverview(s), []);
  const go = (tab: string, params?: Record<string, string>) => router.replace(learningHref(tab, params), { scroll: false });

  if (overview.error) return <ErrorState error={overview.error} onRetry={overview.reload} />;
  if (!overview.data) return <LoadingBlock lines={4} label="Loading your learning overview" />;
  const o = overview.data;

  return (
    <div className="space-y-6">
      <NextStep go={go} />

      <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Current streak" value={`${o.streak_days} day${o.streak_days === 1 ? "" : "s"}`} hint="Consecutive days with recorded learning" />
        <Stat label="Active days (last 30)" value={String(o.active_days_last_30)} />
        <Stat label="Hours logged" value={String(o.hours_logged)} />
        <Stat label="Assessments taken" value={String(o.assessments_taken)} />
      </dl>

      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard title="Active roadmaps" description="Progress is computed from the lessons you completed.">
          {o.roadmaps.length === 0 ? (
            <EmptyState title="No active roadmap yet" hint="Build one from a learning goal and your progress will show here." action={<Button size="sm" onClick={() => go("roadmaps")}>Open Roadmaps</Button>} />
          ) : (
            <ul className="space-y-4">
              {o.roadmaps.map((r) => (
                <li key={r.id} className="space-y-1">
                  <Meter label={r.topic} percent={r.percent} level={r.percent >= 100 ? "done" : "ok"} figure={`Version ${r.version} · ${levelLabel(r.level)}`} />
                  <Button size="sm" variant="ghost" onClick={() => go("roadmaps", { roadmap: r.id })}>Open roadmap<ArrowRight /></Button>
                </li>
              ))}
            </ul>
          )}
        </SectionCard>

        <SectionCard title="Skills" description="Verified levels come only from assessments. Levels you entered yourself are shown separately.">
          {o.verified_skills + o.self_reported_skills === 0 ? (
            <EmptyState title="No skills recorded" hint="Add skills in Profile & goals, then take an assessment to verify them." action={<Button size="sm" onClick={() => go("profile")}>Open Profile</Button>} />
          ) : <SkillSplit verified={o.verified_skills} selfReported={o.self_reported_skills} />}
        </SectionCard>
      </div>

      <SectionCard title="Knowledge gaps" description="Topics where your assessment results are weakest."
                   actions={o.knowledge_gaps.length > 0 ? <Button size="sm" variant="outline" onClick={() => go("profile")}>Details in Profile</Button> : undefined}>
        {o.knowledge_gaps.length === 0
          ? <EmptyState title="No knowledge gaps recorded" hint="Gaps appear after you submit an assessment." action={<Button size="sm" onClick={() => go("assessments")}>Take an assessment</Button>} />
          : <GapBars gaps={o.knowledge_gaps} />}
      </SectionCard>

      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard title="Goals">
          {o.goals.length === 0 ? <EmptyState title="No active goals" action={<Button size="sm" onClick={() => go("profile")}>Create a goal</Button>} /> : (
            <ul className="divide-y text-sm">
              {o.goals.map((g) => (
                <li key={g.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <span className="font-medium">{g.topic}</span>
                  <span className="flex flex-wrap gap-1.5">
                    {g.level && <Badge variant="outline">{levelLabel(g.level)}</Badge>}
                    {g.priority && <Badge variant="secondary">{g.priority} priority</Badge>}
                    {g.target_role && <Badge variant="outline">{g.target_role}</Badge>}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </SectionCard>
        <RecentActivity items={o.recent} />
      </div>
      <Notes notes={[o.note]} />
    </div>
  );
}

function RecentActivity({ items }: { items: Overview["recent"] }) {
  return (
    <SectionCard title="Recent activity">
      {items.length === 0 ? <EmptyState title="No activity yet" hint="Completed lessons, assessments and logged hours appear here." /> : (
        <ul className="divide-y text-sm">
          {items.map((e, i) => (
            <li key={`${e.at}-${i}`} className="flex items-center justify-between gap-3 py-2">
              <span>{activityLabel(e.kind)}{e.title ? `: ${e.title}` : ""}</span>
              <time dateTime={e.at} className="shrink-0 text-xs text-muted-foreground">{dateTimeLabel(e.at)}</time>
            </li>
          ))}
        </ul>
      )}
    </SectionCard>
  );
}

function NextStep({ go }: { go: (tab: string, params?: Record<string, string>) => void }) {
  const rec = useAsync((s) => getRecommendation(s), []);
  const none = rec.error instanceof ApiError && rec.error.status === 404;
  return (
    <SectionCard title="Your next step" description="Chosen by fixed rules from your recorded results; no AI decides this.">
      {rec.error && !none && <ErrorState error={rec.error} onRetry={rec.reload} />}
      {!rec.data && !rec.error && <LoadingBlock lines={2} label="Loading your next step" />}
      {none && <EmptyState title="No active roadmap yet" hint="Create a roadmap from one of your goals to get a recommended next step." action={<Button size="sm" onClick={() => go("roadmaps")}>Go to Roadmaps</Button>} />}
      {rec.data && <NextStepCard rec={rec.data} go={go} />}
    </SectionCard>
  );
}

function NextStepCard({ rec, go }: { rec: Recommendation; go: (tab: string, params?: Record<string, string>) => void }) {
  const evidence = Object.entries(rec.evidence);
  return (
    <div className="space-y-3 text-sm">
      <p className="flex items-center gap-2 font-medium"><Lightbulb className="size-4 text-muted-foreground" aria-hidden />{activityLabel(rec.action)}<Badge variant="outline">rule: {rec.rule}</Badge></p>
      <p>{rec.reason}</p>
      {evidence.length > 0 && (
        <dl className="flex flex-wrap gap-x-6 gap-y-1 text-xs text-muted-foreground">
          {evidence.map(([k, v]) => <div key={k} className="flex gap-1"><dt>{activityLabel(k)}:</dt><dd className="font-medium text-foreground">{typeof v === "object" ? JSON.stringify(v) : String(v)}</dd></div>)}
        </dl>
      )}
      {rec.exercise && <p><span className="text-muted-foreground">Exercise: </span>{rec.exercise}</p>}
      {rec.topics.length > 0 && <p className="flex flex-wrap items-center gap-1.5"><span className="text-muted-foreground">Topics:</span>{rec.topics.map((t) => <Badge key={t} variant="secondary">{t}</Badge>)}</p>}
      {rec.prerequisite && <p><span className="text-muted-foreground">Prerequisite to revisit: </span>{rec.prerequisite}</p>}
      {rec.next_lesson ? (
        <div className="flex flex-wrap items-center gap-3 rounded-lg bg-muted/50 p-3">
          <BookOpen className="size-4 text-muted-foreground" aria-hidden />
          <div className="flex-1"><p className="font-medium">{rec.next_lesson.title}</p>{rec.next_lesson.module && <p className="text-xs text-muted-foreground">{rec.next_lesson.module}</p>}</div>
          <Button size="sm" onClick={() => go("roadmaps", { lesson: rec.next_lesson!.id })}>Open lesson<ArrowRight /></Button>
        </div>
      ) : <p className="text-muted-foreground">No lesson left on this roadmap.</p>}
      <Notes notes={[rec.note]} />
    </div>
  );
}
