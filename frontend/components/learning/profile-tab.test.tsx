import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ProfileTab } from "@/components/learning/profile-tab";
import { ApiError } from "@/services/api-client";
import * as svc from "@/services/learning";
import type { Profile } from "@/types/learning";

vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: vi.fn() }), useSearchParams: () => new URLSearchParams() }));
vi.mock("@/services/learning");

const profile: Profile = {
  id: "p1", experience_level: "intermediate", target_roles: ["Backend developer"], preferences: {},
  skills: [
    { name: "Python", self_reported_level: "advanced", verified_level: "intermediate", verified: true, evidence_count: 5, last_assessed_at: "2026-11-01T10:00:00Z", level_history: [{ at: "2026-11-01T10:00:00Z", level: "intermediate", evidence_count: 5, confidence: "medium" }] },
    { name: "SQL", self_reported_level: "beginner", verified_level: null, verified: false, evidence_count: 1, last_assessed_at: null, level_history: [] },
  ],
  courses: [], projects: [], history: [], verified_skills: 1,
  knowledge_gaps: [{ skill: "Python", topic: "decorators", score: 0.3, evidence: 1 }],
  note: "Skill levels you enter are self-reported.", created_at: "2026-11-01T10:00:00Z", updated_at: "2026-11-01T10:00:00Z",
};

beforeEach(() => {
  vi.mocked(svc.listGoals).mockResolvedValue({ items: [] });
});

describe("ProfileTab", () => {
  it("shows the setup form when the profile does not exist yet", async () => {
    vi.mocked(svc.getProfile).mockRejectedValue(new ApiError(404, "learning_profile_not_found", "You don't have a learning profile yet. Create one first."));
    render(<ProfileTab />);
    expect(await screen.findByText("Set up your learning profile")).toBeInTheDocument();
    expect(screen.getByLabelText("Experience level")).toBeInTheDocument();
    expect(screen.getByLabelText("Target roles")).toBeInTheDocument();
    expect(screen.getByLabelText("First skills")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows other load errors with a retry", async () => {
    vi.mocked(svc.getProfile).mockRejectedValue(new ApiError(500, "internal", "Server broke"));
    render(<ProfileTab />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Server broke");
    expect(screen.getByRole("button", { name: /try again/i })).toBeInTheDocument();
  });

  it("keeps self-reported and verified levels in separate columns", async () => {
    vi.mocked(svc.getProfile).mockResolvedValue(profile);
    render(<ProfileTab />);
    const table = await screen.findByRole("table", { name: /self-reported and verified levels/i });
    expect(within(table).getByRole("columnheader", { name: "Self-reported level" })).toBeInTheDocument();
    expect(within(table).getByRole("columnheader", { name: "Verified level" })).toBeInTheDocument();
    const python = within(within(table).getByRole("row", { name: /Python/ }));
    expect(python.getByLabelText("Self-reported level for Python")).toHaveValue("advanced");
    expect(python.getByText("Verified: Intermediate")).toBeInTheDocument();
    expect(python.getByText(/5 pieces of evidence/)).toBeInTheDocument();
    const sql = within(within(table).getByRole("row", { name: /SQL/ }));
    expect(sql.getByLabelText("Self-reported level for SQL")).toHaveValue("beginner");
    expect(sql.getByText(/Not enough evidence \(1 so far\)/)).toBeInTheDocument();
    expect(sql.queryByText(/Verified:/)).not.toBeInTheDocument();
  });

  it("labels a knowledge gap with fewer than two pieces of evidence as a weak signal", async () => {
    vi.mocked(svc.getProfile).mockResolvedValue(profile);
    render(<ProfileTab />);
    expect(await screen.findByText("Weak signal")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Assess Python" })).toBeInTheDocument();
  });
});
