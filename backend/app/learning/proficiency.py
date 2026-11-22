"""Proficiency estimation from assessment evidence. Pure, deterministic, explicit rules (no LLM involved).

Rules
  * Each graded answer is one piece of evidence with a score in [0, 1], a difficulty and an evaluation method.
  * Weight = difficulty weight x method weight. Exact/test results count fully; model-rubric results count less.
  * Only the most recent WINDOW pieces of evidence are used, so old results age out.
  * A verified level needs at least `min_results` answers from at least `min_assessments` different assessments.
    One quiz is never treated as mastery: below that the level is None ("not enough evidence").
  * The level is the highest difficulty band with at least BAND_MIN answers and a weighted mean >= `pass_score`.
    If no band qualifies the level is None ("below threshold"): we never call a failing result "beginner".
"""
from dataclasses import dataclass, field
from datetime import datetime

LEVELS = ("beginner", "intermediate", "advanced")
DIFFICULTY_WEIGHT = {"beginner": 1.0, "intermediate": 1.5, "advanced": 2.0}
METHOD_WEIGHT = {"exact": 1.0, "tests": 1.0, "llm_rubric": 0.6}
WINDOW = 40
BAND_MIN = 2


@dataclass(frozen=True)
class Evidence:
    assessment_id: str
    topic: str
    difficulty: str
    score: float  # 0..1
    method: str
    at: datetime


@dataclass
class Estimate:
    level: str | None
    evidence_count: int
    assessments: int
    band_scores: dict[str, float | None] = field(default_factory=dict)
    reason: str = ""
    confidence: str = "none"  # none | low | medium | high


def _weight(e: Evidence) -> float:
    return DIFFICULTY_WEIGHT.get(e.difficulty, 1.0) * METHOD_WEIGHT.get(e.method, 0.6)


def _mean(items: list[Evidence]) -> float | None:
    total = sum(_weight(e) for e in items)
    return round(sum(_weight(e) * e.score for e in items) / total, 4) if total else None


def estimate(evidence: list[Evidence], *, min_results: int, min_assessments: int, pass_score: float) -> Estimate:
    recent = sorted(evidence, key=lambda e: e.at)[-WINDOW:]
    assessments = len({e.assessment_id for e in recent})
    bands = {lvl: _mean([e for e in recent if e.difficulty == lvl]) for lvl in LEVELS}
    base = dict(evidence_count=len(recent), assessments=assessments, band_scores=bands)
    if len(recent) < min_results or assessments < min_assessments:
        return Estimate(level=None, reason="not_enough_evidence", confidence="none", **base)
    for lvl in reversed(LEVELS):
        in_band = [e for e in recent if e.difficulty == lvl]
        mean = bands[lvl]
        if len(in_band) >= BAND_MIN and mean is not None and mean >= pass_score:
            confidence = "high" if len(recent) >= 15 and assessments >= 3 else "medium" if len(recent) >= 10 else "low"
            return Estimate(level=lvl, reason="met_threshold", confidence=confidence, **base)
    return Estimate(level=None, reason="below_threshold", confidence="low", **base)


def topic_gaps(evidence: list[Evidence], *, gap_score: float) -> list[dict]:
    """Topics whose weighted mean score is below `gap_score`. `evidence` is how many answers support it (1 = weak signal)."""
    by_topic: dict[str, list[Evidence]] = {}
    for e in sorted(evidence, key=lambda x: x.at)[-WINDOW:]:
        by_topic.setdefault(e.topic, []).append(e)
    gaps = []
    for topic, items in by_topic.items():
        mean = _mean(items)
        if mean is not None and mean < gap_score:
            gaps.append({"topic": topic, "score": mean, "evidence": len(items)})
    return sorted(gaps, key=lambda g: g["score"])
