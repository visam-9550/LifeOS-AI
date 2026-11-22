import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { InterviewsTab } from "@/components/learning/interviews-tab";

const DIMS = ["technical_correctness", "clarity", "completeness", "problem_solving", "communication", "practical_understanding"];
vi.mock("@/services/learning-mentor", () => ({
  listRoles: vi.fn(async () => [{ name: "Backend Developer", custom: false, requirements: [] }]),
  listInterviews: vi.fn(async () => ({ items: [] })),
  getInterview: vi.fn(), finishInterview: vi.fn(),
  startInterview: vi.fn(async () => ({
    id: "i1", role: "Backend Developer", level: "intermediate", kind: "technical", status: "in_progress", summary: null, answers: [], created_at: "2026-01-01T00:00:00Z",
    questions: [{ id: "q1", text: "What is an index?", topic: "databases", follow_up_of: null }, { id: "q2", text: "Explain REST.", topic: "apis", follow_up_of: null }, { id: "q3", text: "What is a race condition?", topic: "concurrency", follow_up_of: null }],
  })),
  answerInterview: vi.fn(async () => ({
    question_id: "q1", overall_percent: 70, strengths: [{ point: "Clear definition", quote: "a lookup structure" }], improvements: [], note: "Scored 0-5 per dimension.",
    follow_up: { id: "q4", text: "When would an index hurt?" },
    dimensions: DIMS.map((d) => ({ dimension: d, score: 3, reason: "ok", evidence_quote: d === "clarity" ? "a lookup structure" : "", quote_verified: d === "clarity" })),
  })),
}));

describe("InterviewsTab", () => {
  it("evaluates an answer, shows quote verification, adds the follow-up and locks the question", async () => {
    render(<InterviewsTab />);
    await screen.findByRole("option", { name: "Backend Developer" });
    await userEvent.click(screen.getByRole("button", { name: /Start interview/ }));
    await userEvent.type(await screen.findByLabelText("Your answer"), "An index is a lookup structure.");
    await userEvent.click(screen.getByRole("button", { name: "Submit answer" }));
    expect((await screen.findAllByText("Quote verified")).length).toBeGreaterThan(0);
    expect(screen.getByText("70%")).toBeInTheDocument();
    expect(screen.getByLabelText("Your answer")).toHaveAttribute("readonly");
    expect(screen.getByText(/answered and locked/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Submit answer" })).toBeNull();
    expect(screen.getByText("Follow-up")).toBeInTheDocument();
  });
});
