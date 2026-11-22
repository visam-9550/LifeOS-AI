import { describe, expect, it } from "vitest";
import { goalDiff, goalInput, goalToForm, parseSkills, validateGoal } from "@/lib/learning-profile-input";
import type { Goal } from "@/types/learning";

const goal: Goal = { id: "g1", topic: "Learn Python", level: "beginner", target_date: "2027-01-01", hours_per_week: 5, status: "active", has_roadmap: false, has_study_plan: false, target_role: null, skills: ["python"], priority: "high" };

describe("parseSkills", () => {
  it("parses names with and without levels and never guesses a level", () => {
    expect(parseSkills("Python: intermediate, SQL, Git (beginner)").skills).toEqual([{ name: "Python", level: "intermediate" }, { name: "SQL" }, { name: "Git", level: "beginner" }]);
  });
  it("reports an invalid level instead of dropping it", () => {
    const r = parseSkills("Rust: expert");
    expect(r.skills).toEqual([]);
    expect(r.errors[0]).toContain("not a level");
  });
});

describe("goal form", () => {
  it("validates topic and hours", () => {
    expect(validateGoal({ ...goalToForm(), topic: " " })).toMatch(/topic/);
    expect(validateGoal({ ...goalToForm(), topic: "x", hours_per_week: "61" })).toMatch(/1 to 60/);
    expect(validateGoal({ ...goalToForm(), topic: "x", hours_per_week: "6" })).toBeNull();
  });
  it("omits empty optional fields on create", () => {
    expect(goalInput({ ...goalToForm(), topic: " Go ", skills: "go, sql" })).toEqual({ topic: "Go", skills: ["go", "sql"] });
  });
  it("sends only changed fields on edit and clears a removed date", () => {
    expect(goalDiff(goal, goalToForm(goal))).toEqual({});
    expect(goalDiff(goal, { ...goalToForm(goal), hours_per_week: "8", target_date: "" })).toEqual({ hours_per_week: 8, clear_target_date: true });
  });
});
