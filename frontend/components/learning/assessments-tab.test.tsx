import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AssessmentsTab } from "@/components/learning/assessments-tab";
import { ApiError } from "@/services/api-client";
import * as svc from "@/services/learning";
import type { Assessment, AssessmentResults } from "@/types/learning";

let search = "";
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: vi.fn() }), useSearchParams: () => new URLSearchParams(search) }));
vi.mock("@/services/learning");

const assessment: Assessment = {
  id: "a1", skill: "Python", level: "beginner", status: "created", created_at: "2026-11-01T10:00:00Z", note: "AI-generated questions.",
  questions: [
    { id: "q1", type: "mcq", topic: "basics", text: "What is 1+1?", difficulty: "beginner", notice: null, options: [{ key: "A", text: "1" }, { key: "B", text: "2" }, { key: "C", text: "3" }, { key: "D", text: "4" }] },
    { id: "q2", type: "coding", topic: "loops", text: "Write a loop", difficulty: "beginner", notice: "Reviewed against a rubric by a model. Code is not run.", options: [] },
  ],
};

const results: AssessmentResults = {
  assessment_id: "a1", skill: "Python", score_percent: 75, answered: 2, skipped: 0, submitted_at: "2026-11-01T11:00:00Z", note: "Scores come from fixed rules.",
  results: [
    { question_id: "q1", type: "mcq", topic: "basics", difficulty: "beginner", question: "What is 1+1?", your_answer: "B", correct_answer: "B", score: 1, method: "exact", explanation: "Two.", missed_criteria: [], executed: false },
    { question_id: "q2", type: "coding", topic: "loops", difficulty: "beginner", question: "Write a loop", your_answer: "for i in x: pass", correct_answer: null, score: 0.5, method: "llm_rubric", explanation: "", missed_criteria: ["Handles empty input"], executed: false },
  ],
  proficiency: { skill: "Python", verified_level: null, reason: "insufficient_evidence", confidence: "low", evidence_count: 2, assessments: 1, band_scores: { beginner: 0.75, intermediate: null }, previous_level: null, message: "Not enough evidence yet to verify a level. Take more assessments." },
  gaps: [{ topic: "loops", score: 0.5, evidence: 1, weak_signal: true }],
};

beforeEach(() => {
  vi.resetAllMocks();
  search = "";
  vi.mocked(svc.listAssessments).mockResolvedValue({ items: [] });
});

async function startAndAnswer() {
  vi.mocked(svc.createAssessment).mockResolvedValue(assessment);
  render(<AssessmentsTab />);
  fireEvent.change(await screen.findByLabelText("Skill"), { target: { value: "Python" } });
  fireEvent.click(screen.getByRole("button", { name: "Create assessment" }));
  expect(await screen.findByText(/What is 1+1?/)).toBeInTheDocument();
  expect(screen.getByText("Reviewed against a rubric by a model. Code is not run.")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("radio", { name: /B\. 2/ }));
  fireEvent.change(screen.getByLabelText("Your answer to question 2"), { target: { value: "for i in x: pass" } });
}

describe("AssessmentsTab", () => {
  it("prefills the skill from ?skill=", async () => {
    search = "skill=Rust";
    render(<AssessmentsTab />);
    expect(await screen.findByLabelText("Skill")).toHaveValue("Rust");
    expect(await screen.findByText("No assessments yet")).toBeInTheDocument();
  });

  it("submits answers and shows results with the no-verified-level message", async () => {
    await startAndAnswer();
    vi.mocked(svc.submitAssessment).mockResolvedValue(results);
    fireEvent.click(screen.getByRole("button", { name: "Submit answers" }));
    await waitFor(() => expect(svc.submitAssessment).toHaveBeenCalledWith("a1", [{ question_id: "q1", response: "B" }, { question_id: "q2", response: "for i in x: pass" }]));
    expect(await screen.findByText("No verified level yet")).toBeInTheDocument();
    expect(screen.getByText(results.proficiency.message)).toBeInTheDocument();
    expect(screen.getByText("Exact match")).toBeInTheDocument();
    expect(screen.getByText("Model-graded rubric")).toBeInTheDocument();
    expect(screen.getByText("Handles empty input")).toBeInTheDocument();
    expect(screen.getByText("Weak signal")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Score" })).toHaveAttribute("aria-valuenow", "75");
  });

  it("handles a 409 on submit by showing the saved results", async () => {
    await startAndAnswer();
    vi.mocked(svc.submitAssessment).mockRejectedValue(new ApiError(409, "assessment_already_submitted", "Already submitted"));
    vi.mocked(svc.getAssessmentResults).mockResolvedValue(results);
    fireEvent.click(screen.getByRole("button", { name: "Submit answers" }));
    expect(await screen.findByText(/already submitted, so these are the saved results/)).toBeInTheDocument();
    expect(screen.getByText("No verified level yet")).toBeInTheDocument();
  });

  it("shows the server message when creating fails", async () => {
    vi.mocked(svc.createAssessment).mockRejectedValue(new ApiError(502, "llm_unavailable", "The model is unavailable"));
    render(<AssessmentsTab />);
    fireEvent.change(await screen.findByLabelText("Skill"), { target: { value: "Go" } });
    fireEvent.click(screen.getByRole("button", { name: "Create assessment" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The model is unavailable");
  });
});
