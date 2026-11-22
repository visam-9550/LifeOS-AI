import { describe, expect, it } from "vitest";
import { activityLabel, cleanAnswers, dateTimeLabel, gapPercent, gapStatusLabel, isWeakSignal, learningHref, levelLabel, rankGaps, roadmapOfLesson, splitList } from "@/lib/learning-format";

describe("learning helpers", () => {
  it("builds tab URLs", () => {
    expect(learningHref("overview")).toBe("/learning");
    expect(learningHref("roadmaps")).toBe("/learning?tab=roadmaps");
    expect(learningHref("assessments", { skill: "C++ & Go" })).toBe("/learning?tab=assessments&skill=C%2B%2B+%26+Go");
    expect(learningHref("roadmaps", { lesson: "abc:l1", roadmap: null })).toBe("/learning?tab=roadmaps&lesson=abc%3Al1");
  });
  it("labels gap status without calling a claim verified", () => {
    expect(gapStatusLabel("met")).toBe("Met (verified)");
    expect(gapStatusLabel("met_self_reported")).toBe("Claimed, not verified");
    expect(gapStatusLabel("gap")).toBe("Gap");
  });
  it("splits and de-duplicates lists", () => {
    expect(splitList("Backend dev,  data engineer ; backend dev\n")).toEqual(["Backend dev", "data engineer"]);
    expect(splitList("  ")).toEqual([]);
  });
  it("handles gap scores", () => {
    expect(gapPercent(0.456)).toBe(46);
    expect(gapPercent(2)).toBe(100);
    expect(isWeakSignal({ evidence: 1 })).toBe(true);
    expect(isWeakSignal({ evidence: 2 })).toBe(false);
    expect(rankGaps([{ score: 0.8 }, { score: 0.2 }]).map((g) => g.score)).toEqual([0.2, 0.8]);
  });
  it("parses composite lesson ids", () => {
    expect(roadmapOfLesson("64a1:m1l2")).toBe("64a1");
    expect(roadmapOfLesson("nocolon")).toBe("");
  });
  it("drops blank answers", () => expect(cleanAnswers({ "1": "B", "2": " " })).toEqual({ "1": "B" }));
  it("formats labels and dates", () => {
    expect(levelLabel("advanced")).toBe("Advanced");
    expect(levelLabel(null)).toBe("");
    expect(activityLabel("lesson_completed")).toBe("Lesson completed");
    expect(dateTimeLabel("not a date")).toBe("");
    expect(dateTimeLabel("2026-11-05T10:30:00Z")).toContain("2026");
  });
});

import { methodLabel, scorePercent } from "@/lib/learning-format";
describe("assessment helpers", () => {
  it("labels methods", () => {
    expect(methodLabel("exact")).toBe("Exact match");
    expect(methodLabel("llm_rubric")).toBe("Model-graded rubric");
  });
  it("rounds scores", () => expect(scorePercent(0.666)).toBe(67));
});
