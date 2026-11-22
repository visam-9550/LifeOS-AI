"use client";

import { useRef } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { AssessmentsTab } from "@/components/learning/assessments-tab";
import { CareerTab } from "@/components/learning/career-tab";
import { CodeTab } from "@/components/learning/code-tab";
import { DocumentsTab } from "@/components/learning/documents-tab";
import { InterviewsTab } from "@/components/learning/interviews-tab";
import { OverviewTab } from "@/components/learning/overview-tab";
import { ProfileTab } from "@/components/learning/profile-tab";
import { ProjectsTab } from "@/components/learning/projects-tab";
import { RoadmapsTab } from "@/components/learning/roadmaps-tab";
import { TutorTab } from "@/components/learning/tutor-tab";
import { cn } from "@/lib/utils";

// 14 product sections grouped into 10 tabs:
// Overview = dashboard + progress dashboard + next-step recommendation; Profile = skill profile + goals + knowledge-gap insights;
// Roadmaps = roadmap builder + module/lesson viewer; Assessments = quiz/assessment interface.
const TABS = [
  { id: "overview", label: "Overview", Panel: OverviewTab },
  { id: "profile", label: "Profile & goals", Panel: ProfileTab },
  { id: "roadmaps", label: "Roadmaps", Panel: RoadmapsTab },
  { id: "assessments", label: "Assessments", Panel: AssessmentsTab },
  { id: "tutor", label: "Tutor", Panel: TutorTab },
  { id: "code", label: "Coding mentor", Panel: CodeTab },
  { id: "projects", label: "Projects", Panel: ProjectsTab },
  { id: "career", label: "Career", Panel: CareerTab },
  { id: "interviews", label: "Interviews", Panel: InterviewsTab },
  { id: "documents", label: "Documents", Panel: DocumentsTab },
] as const;

export function LearningWorkspace() {
  const router = useRouter();
  const params = useSearchParams();
  const list = useRef<HTMLDivElement>(null);
  const active = TABS.find((t) => t.id === params.get("tab")) ?? TABS[0];

  function select(id: string) {
    router.replace(id === "overview" ? "/learning" : `/learning?tab=${id}`, { scroll: false });
  }

  function onKeyDown(event: React.KeyboardEvent, index: number) {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!step && event.key !== "Home" && event.key !== "End") return;
    event.preventDefault();
    const next = event.key === "Home" ? 0 : event.key === "End" ? TABS.length - 1 : (index + step + TABS.length) % TABS.length;
    select(TABS[next].id);
    list.current?.querySelectorAll<HTMLElement>('[role="tab"]')[next]?.focus();
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-4 sm:p-8">
      <header className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Learning &amp; career</h1>
        <p className="text-sm text-muted-foreground">
          Progress and skill levels here come from what you completed and from assessments. Lessons, plans and questions are AI-generated; code is never run for you.
        </p>
      </header>

      <div ref={list} role="tablist" aria-label="Learning sections" className="flex gap-1 overflow-x-auto border-b">
        {TABS.map((tab, i) => (
          <button key={tab.id} id={`tab-${tab.id}`} role="tab" type="button" aria-selected={tab.id === active.id} aria-controls={`panel-${tab.id}`}
                  tabIndex={tab.id === active.id ? 0 : -1} onClick={() => select(tab.id)} onKeyDown={(e) => onKeyDown(e, i)}
                  className={cn("-mb-px shrink-0 border-b-2 px-3 py-2 text-sm font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
                    tab.id === active.id ? "border-primary text-foreground" : "border-transparent text-muted-foreground hover:text-foreground")}>
            {tab.label}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`panel-${active.id}`} aria-labelledby={`tab-${active.id}`} tabIndex={0} className="outline-none">
        <active.Panel />
      </div>
    </div>
  );
}
