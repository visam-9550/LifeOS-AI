"""Chooses the next learning activity from stored evidence using app.learning.adaptive (no model involved)."""
from typing import Any

from bson import ObjectId
from pydantic import BaseModel

from app.core.config import Settings
from app.core.errors import RecordNotFoundError
from app.learning import adaptive
from app.repositories.learning_repository import LearningProgressRepository
from app.repositories.owned import OwnedRepository
from app.schemas.learning_profile import skill_key
from app.services.learning.profile_service import ProfileService
from app.services.learning.roadmap_service import RoadmapService, lesson_key
from app.services.learning_service import LearningService


class RecommendationOut(BaseModel):
    action: str  # advance | additional_practice | assign_exercise | repeat_concept | revision_material | reassess_prerequisite
    rule: str
    reason: str
    confidence: str
    evidence: dict[str, Any]
    roadmap_id: str | None = None
    next_lesson: dict[str, Any] | None = None
    exercise: str | None = None
    topics: list[str] = []
    prerequisite: str | None = None
    note: str = "Chosen by fixed rules from your recorded results. The thresholds are configurable and no AI decides this."


class AdaptiveService:
    def __init__(self, settings: Settings, roadmaps: RoadmapService, learning: LearningService, profile: ProfileService, progress: LearningProgressRepository,
                 assessments: OwnedRepository, results: OwnedRepository, roadmap_repo: OwnedRepository) -> None:
        self._s = settings
        self._roadmaps = roadmaps
        self._learning = learning
        self._profile = profile
        self._progress = progress
        self._assessments = assessments
        self._results = results
        self._roadmap_repo = roadmap_repo

    async def _pick(self, user_id: ObjectId, roadmap: str | None, goal: str | None) -> dict[str, Any]:
        if roadmap:
            return await self._roadmaps.get(user_id, roadmap)
        query: dict[str, Any] = {"status": "active"}
        if goal:
            query["goal_id"] = (await self._learning.resolve_goal(user_id, goal)).id
        doc = await self._roadmap_repo.find_one(user_id, query, newest=True)
        if doc is None:
            raise RecordNotFoundError("You have no active roadmap yet. Create one first.")
        return doc

    async def recommend(self, user_id: ObjectId, roadmap: str | None = None, goal: str | None = None) -> RecommendationOut:
        doc = await self._pick(user_id, roadmap, goal)
        done = await self._roadmaps.completed_keys(user_id, doc["goal_id"])
        skipped = set(doc.get("skipped", []))
        ordered = [(m, les) for p in doc["phases"] for m in p["modules"] for les in m["lessons"] if les["id"] not in skipped]
        pending = next(((m, les) for m, les in ordered if lesson_key(les["title"]) not in done), None)
        rid = str(doc["_id"])
        next_lesson = {"id": f"{rid}:{pending[1]['id']}", "title": pending[1]["title"], "module": pending[0]["title"]} if pending else None
        module = pending[0] if pending else None

        events = [e for e in await self._progress.events(user_id, doc["goal_id"], "lesson_completed") if e.data.get("check_percent") is not None]
        last_check = events[-1].data["check_percent"] if events else None

        skill_keys = {skill_key(s["name"]) for s in doc["required_skills"]}
        last_assessment = None
        for a in await self._assessments.list(user_id, {"status": "submitted"}, limit=20):
            if a["skill_key"] in skill_keys and (a.get("outcome") or {}).get("score_percent") is not None:
                last_assessment = a["outcome"]["score_percent"]
                break
        profile = await self._profile.maybe_get(user_id)
        gaps = [g["topic"] for g in (profile.knowledge_gaps if profile else []) if g.get("skill_key") in skill_keys]
        exercise = (module["exercises"][0] if module and module["exercises"] else (module["project"] if module and module["project"] else None))
        prerequisite = module["prerequisites"][-1] if module and module["prerequisites"] else None

        rec = adaptive.recommend(
            adaptive.Signals(last_check_percent=last_check, last_assessment_percent=last_assessment, gaps=gaps, prerequisite=prerequisite,
                             next_lesson=next_lesson, exercise=exercise, lessons_done=len([1 for _, les in ordered if lesson_key(les["title"]) in done]),
                             lessons_total=len(ordered)),
            advance=self._s.adaptive_advance_score, practice=self._s.adaptive_practice_score, repeat=self._s.adaptive_repeat_score)
        return RecommendationOut(action=rec.action, rule=rec.rule, reason=rec.reason, confidence=rec.confidence, evidence=rec.evidence, roadmap_id=rid,
                                 next_lesson=rec.next_lesson, exercise=rec.exercise, topics=rec.topics, prerequisite=rec.prerequisite)
