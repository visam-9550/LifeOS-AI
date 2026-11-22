"""Adaptive next-step rules. Pure and deterministic: thresholds come from settings, evidence comes from stored results, and no
model is involved in the decision (a model may only EXPLAIN a recommendation elsewhere, never choose or score one).

Rules, in order (the rule id is returned with every recommendation so a decision can always be traced):
  R0 every lesson is done                 -> advance          (take a final assessment)
  R1 no check or assessment evidence yet  -> advance          (low confidence: take a check to learn more)
  R2 score >= advance, no known gaps      -> advance
  R3 score >= advance, but weak topics    -> additional_practice on those topics
  R4 practice <= score < advance          -> assign_exercise  (a practical exercise from the module)
  R5 repeat <= score < practice           -> repeat_concept   (the same lesson again)
  R6 score < repeat, a prerequisite exists-> reassess_prerequisite
  R7 score < repeat, no prerequisite      -> revision_material
"""
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Signals:
    last_check_percent: float | None  # latest lesson knowledge check
    last_assessment_percent: float | None  # latest skill assessment for the roadmap's skills
    gaps: list[str] = field(default_factory=list)
    prerequisite: str | None = None  # the module this lesson builds on
    next_lesson: dict[str, Any] | None = None
    exercise: str | None = None
    lessons_done: int = 0
    lessons_total: int = 0


@dataclass(frozen=True)
class Recommendation:
    action: str
    rule: str
    reason: str
    confidence: str
    evidence: dict[str, Any]
    next_lesson: dict[str, Any] | None
    exercise: str | None = None
    topics: list[str] = field(default_factory=list)
    prerequisite: str | None = None


def recommend(s: Signals, *, advance: float, practice: float, repeat: float) -> Recommendation:
    score, source = (s.last_check_percent, "lesson knowledge check") if s.last_check_percent is not None else (s.last_assessment_percent, "skill assessment")
    evidence = {"score_percent": score, "source": source if score is not None else None, "lessons_done": s.lessons_done,
                "lessons_total": s.lessons_total, "thresholds_percent": {"advance": advance * 100, "practice": practice * 100, "repeat": repeat * 100}}
    base = dict(evidence=evidence, next_lesson=s.next_lesson)
    if s.lessons_total and s.lessons_done >= s.lessons_total:
        return Recommendation("advance", "R0", "You have completed every lesson in this roadmap. Take a final skill assessment to verify what you learned.",
                              "high", evidence, None)
    if score is None:
        why = "No knowledge check or assessment result yet, so there is nothing to adapt to. Continue, and take a check to get a personalised next step."
        return Recommendation("advance", "R1", why, "low", **base)
    pct = score / 100
    if pct >= advance:
        if s.gaps:
            return Recommendation("additional_practice", "R3", f"Your {source} score ({score:g}%) clears the bar, but these topics are still weak.", "high",
                                  topics=s.gaps[:5], **base)
        return Recommendation("advance", "R2", f"Your {source} score ({score:g}%) is at or above {advance * 100:g}%: move on to the next lesson.", "high", **base)
    if pct >= practice:
        return Recommendation("assign_exercise", "R4", f"Your {source} score ({score:g}%) is solid but not yet strong: apply it in a practical exercise before moving on.",
                              "medium", exercise=s.exercise, topics=s.gaps[:5], **base)
    if pct >= repeat:
        return Recommendation("repeat_concept", "R5", f"Your {source} score ({score:g}%) suggests the concept has not settled: go through this lesson again.",
                              "medium", topics=s.gaps[:5], **base)
    if s.prerequisite:
        return Recommendation("reassess_prerequisite", "R6", f"Your {source} score ({score:g}%) is low, and this builds on '{s.prerequisite}'. Reassess that first.",
                              "medium", prerequisite=s.prerequisite, topics=s.gaps[:5], **base)
    return Recommendation("revision_material", "R7", f"Your {source} score ({score:g}%) is low: revise the basics before continuing.", "medium",
                          topics=s.gaps[:5], **base)
