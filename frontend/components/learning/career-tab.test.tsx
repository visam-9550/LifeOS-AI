import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CareerTab } from "@/components/learning/career-tab";

const DISCLAIMER = "Estimate only: not a prediction of hiring, pay or placement.";
vi.mock("@/services/learning-mentor", () => ({
  listRoles: vi.fn(async () => [{ name: "Backend Developer", custom: false, requirements: [] }]),
  getAlignment: vi.fn(async () => ({
    role: "Backend Developer", alignment_percent: 62.5, verified_percent: 25, met: 1, total: 2, changed_since_last: null, disclaimer: DISCLAIMER, computed_at: "2026-01-01T00:00:00Z",
    requirements: [
      { requirement: "Python", needed_level: "intermediate", your_level: "advanced", source: "verified", matched_skill: "python", status: "verified_meets", weight: 3, steps_to_target: 0 },
      { requirement: "SQL", needed_level: "intermediate", your_level: null, source: null, matched_skill: null, status: "missing", weight: 3, steps_to_target: 2 },
    ],
  })),
  getCareerRoadmap: vi.fn(async () => ({ role: "Backend Developer", alignment_percent: 62.5, steps: [], history: [{ at: "2026-01-01T00:00:00Z", role: "Backend Developer", alignment_percent: 62.5, verified_percent: 25 }], disclaimer: DISCLAIMER })),
  createCareerGoals: vi.fn(), deleteCustomRole: vi.fn(), saveCustomRole: vi.fn(), reviewResume: vi.fn(), analyzeJob: vi.fn(),
}));

describe("CareerTab", () => {
  it("shows the estimate, the verified share and the disclaimer together", async () => {
    render(<CareerTab />);
    expect(await screen.findByText("62.5%")).toBeInTheDocument();
    expect(screen.getByText("verified by assessments")).toBeInTheDocument();
    expect(screen.getByText("25%")).toBeInTheDocument();
    expect(screen.getAllByText(DISCLAIMER).length).toBeGreaterThan(0);
    expect(screen.getByText("Verified: meets")).toBeInTheDocument();
    expect(screen.getByText("Missing")).toBeInTheDocument();
  });
});
