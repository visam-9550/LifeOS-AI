import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { CodeTab } from "@/components/learning/code-tab";

vi.mock("@/services/learning-mentor", () => ({
  listCodeReviews: vi.fn(async () => ({ items: [] })),
  getCodeReview: vi.fn(),
  reviewCode: vi.fn(async () => ({
    id: "r1", language: "python", summary: "Reads fine but misses an edge case.", overall: 3.5, executed: false, execution: null,
    note: "Reviewed by reading only. The code was not run.", created_at: "2026-01-01T00:00:00Z",
    scores: [{ category: "correctness", score: 3, reason: "Off by one" }, { category: "security", score: 5, reason: "No issues seen" }],
    findings: [{ category: "edge_cases", severity: "warning", line: 2, message: "Empty list crashes", suggestion: "Guard it" }],
    complexity: { time: "O(n)", space: "O(1)", notes: "" }, suggested_tests: [{ name: "empty", input: "[]", expected: "0" }], hints: [], refactoring: [],
  })),
}));

describe("CodeTab", () => {
  it("shows the not-run note, findings and highlights the referenced line", async () => {
    render(<CodeTab />);
    await userEvent.type(screen.getByLabelText("Code"), "a = 1{enter}b = 2");
    await userEvent.click(screen.getByRole("button", { name: /Review my code/ }));
    expect(await screen.findByText("Not run")).toBeInTheDocument();
    expect(screen.getByText("Reviewed by reading only. The code was not run.")).toBeInTheDocument();
    expect(screen.getByText("Empty list crashes")).toBeInTheDocument();
    expect(screen.getByText(/suggested: not run/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Line 2" }));
    expect(document.querySelector("[data-highlight]")).toHaveTextContent("b = 2");
  });
});
