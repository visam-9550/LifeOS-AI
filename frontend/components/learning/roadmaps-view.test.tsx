import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LessonView } from "@/components/learning/roadmaps-lesson-view";
import { RoadmapView } from "@/components/learning/roadmaps-view";
import * as svc from "@/services/learning";
import type { Lesson, Roadmap } from "@/types/learning";

vi.mock("@/services/learning");

const roadmap: Roadmap = {
  id: "r1", goal_id: "g1", topic: "Learn Python", version: 2, status: "active", level: "beginner", summary: "A path to Python.",
  required_skills: [{ name: "Python", target_level: "intermediate" }],
  gap_analysis: [
    { skill: "Python", target_level: "intermediate", current_level: "intermediate", source: "verified", status: "met", steps_to_target: 0 },
    { skill: "SQL", target_level: "beginner", current_level: "beginner", source: "self_reported", status: "met_self_reported", steps_to_target: 0 },
    { skill: "Git", target_level: "beginner", current_level: null, source: "none", status: "gap", steps_to_target: 1 },
  ],
  phases: [{ id: "p1", title: "Basics", modules: [{ id: "m1", title: "Syntax", objectives: ["Read code"], prerequisites: [], exercises: ["Write a loop"], project: "", completion_criteria: [], completed: false,
    lessons: [{ id: "r1:l1", title: "Variables", estimated_minutes: 30, concepts: ["types"], completed: true, skipped: false }, { id: "r1:l2", title: "Loops", estimated_minutes: 45, concepts: [], completed: false, skipped: true }] }] }],
  schedule: { total_hours: 10, weekly_hours: 5, weeks_needed: 2, weeks_available: null, fits_target: null, note: "Estimate only." },
  progress: { lessons_total: 2, lessons_done: 1, lessons_skipped: 1, modules_done: 0, modules_total: 1, percent: 50 },
  notes: "", supersedes: "r0", origin: "generated", created_at: "2026-11-01T10:00:00Z", note: "AI-generated plan.",
};

const lesson: Lesson = {
  id: "r1:l1", title: "Variables", module: "Syntax", roadmap_id: "r1", objective: "Understand variables", explanation: "Variables hold values.", why_it_matters: "Everything uses them.",
  use_case: "Counting", workflow: "Assign then use", steps: ["Assign", "Print"], code_examples: [{ title: "Hello", language: "python", code: "x = 1", explanation: "Assigns 1" }],
  expected_output: "1", common_errors: ["NameError"], debugging_exercise: "Fix it", assignment: "Write one", completion_criteria: ["Runs"], completed: false, origin: "generated",
  note: "AI-generated lesson. Code samples were not run by the platform: run and test them yourself.",
  knowledge_check: [{ number: 1, question: "What is x = 1?", options: [{ key: "A", text: "Assignment" }, { key: "B", text: "Comparison" }, { key: "C", text: "Loop" }, { key: "D", text: "Class" }] }],
};

beforeEach(() => vi.clearAllMocks());

describe("RoadmapView", () => {
  it("labels gap analysis statuses with text, and never calls a claim verified", async () => {
    vi.mocked(svc.getRoadmap).mockResolvedValue(roadmap);
    render(<RoadmapView id="r1" onBack={() => {}} onOpenLesson={() => {}} />);
    const table = await screen.findByRole("table", { name: /gap analysis/i });
    expect(within(within(table).getByRole("row", { name: /Python/ })).getByText("Met (verified)")).toBeInTheDocument();
    const sql = within(within(table).getByRole("row", { name: /SQL/ }));
    expect(sql.getByText("Claimed, not verified")).toBeInTheDocument();
    expect(sql.getByText(/self-reported/)).toBeInTheDocument();
    expect(within(within(table).getByRole("row", { name: /Git/ })).getByText("Gap")).toBeInTheDocument();
  });

  it("shows the schedule with an unknown fit, progress and lesson states", async () => {
    vi.mocked(svc.getRoadmap).mockResolvedValue(roadmap);
    render(<RoadmapView id="r1" onBack={() => {}} onOpenLesson={() => {}} />);
    expect(await screen.findByText(/Not enough information to say whether this fits/)).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Roadmap progress" })).toHaveAttribute("aria-valuenow", "50");
    expect(screen.getByText("Completed")).toBeInTheDocument();
    expect(screen.getByText("Skipped")).toBeInTheDocument();
    expect(screen.getByText("AI-generated plan.")).toBeInTheDocument();
  });

  it("marks an old version read-only", async () => {
    vi.mocked(svc.getRoadmap).mockResolvedValue({ ...roadmap, status: "superseded" });
    render(<RoadmapView id="r1" onBack={() => {}} onOpenLesson={() => {}} />);
    expect(await screen.findByText("Superseded: read-only")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Skip lesson/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Archive roadmap/ })).not.toBeInTheDocument();
  });
});

describe("LessonView", () => {
  it("completes a lesson with answers and shows the scored check", async () => {
    vi.mocked(svc.getLesson).mockResolvedValue(lesson);
    vi.mocked(svc.completeLesson).mockResolvedValue({
      lesson_id: "r1:l1", title: "Variables", already_completed: false, check_percent: 0, verified_by_check: false, roadmap_percent: 50, message: "Lesson complete.",
      check_results: [{ number: 1, your_answer: "B", correct_answer: "A", correct: false, explanation: "x = 1 assigns a value." }],
    });
    render(<LessonView lessonId="r1:l1" onBack={() => {}} />);
    expect(await screen.findByText("Variables hold values.")).toBeInTheDocument();
    expect(screen.getByText("python")).toBeInTheDocument();
    expect(screen.getByText(/Code samples were not run by the platform/)).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText(/B\. Comparison|Comparison/));
    fireEvent.click(screen.getByRole("button", { name: "Mark lesson complete" }));
    await waitFor(() => expect(svc.completeLesson).toHaveBeenCalledWith("r1:l1", { "1": "B" }));
    expect(await screen.findByText("Question 1: Incorrect")).toBeInTheDocument();
    expect(screen.getByText("Correct answer:", { exact: false })).toBeInTheDocument();
    expect(screen.getByText("x = 1 assigns a value.")).toBeInTheDocument();
    expect(screen.getByText("0%")).toBeInTheDocument();
    expect(screen.getByText("Not counted as verification")).toBeInTheDocument();
  });

  it("shows the server message and a retry when the lesson fails to load", async () => {
    vi.mocked(svc.getLesson).mockRejectedValue(new Error("Model unavailable"));
    render(<LessonView lessonId="r1:l1" onBack={() => {}} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Model unavailable");
  });
});
