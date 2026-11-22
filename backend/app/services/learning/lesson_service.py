"""Lesson content (generated lazily, cached), completion with an optional knowledge check, and the progress overview.

Generated lessons never count as progress. A lesson is complete only because the user completed it; when they also answer the
knowledge check, the result is scored by fixed rules and reported next to the completion (it never blocks or invents it).
"""
import hashlib
import json
from datetime import timedelta
from typing import Any

from bson import ObjectId
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.config import Settings
from app.core.errors import RecordNotFoundError, ToolValidationError
from app.prompts.learning_m4 import LESSON_SYSTEM, LESSON_USER
from app.repositories.learning_repository import LearningProgressRepository
from app.repositories.owned import OwnedRepository
from app.schemas import learning_roadmap as r
from app.schemas.learning_assessment import LETTERS
from app.services.learning.profile_service import ProfileService
from app.services.learning.roadmap_service import RoadmapService, lesson_key
from app.services.llm_service import LLMProvider
from app.utils.time import utcnow


def valid_checks(draft: r.LessonContentDraft) -> list[dict[str, Any]]:
    out = []
    for c in draft.knowledge_check:
        options = [o for o in c.options if o][:4]
        if c.question and len(options) == 4 and c.answer_index is not None and 0 <= c.answer_index < 4:
            out.append({"question": c.question, "options": options, "answer_index": c.answer_index, "explanation": c.explanation})
    return out


class LessonService:
    def __init__(self, settings: Settings, roadmaps: RoadmapService, lessons: OwnedRepository, progress: LearningProgressRepository,
                 llm: LLMProvider) -> None:
        self._s = settings
        self._roadmaps = roadmaps
        self._lessons = lessons
        self._progress = progress
        self._llm = llm

    async def locate(self, user_id: ObjectId, composite: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        rid, _, lid = composite.partition(":")
        if not lid:
            raise RecordNotFoundError()
        doc = await self._roadmaps.get(user_id, rid)
        for p in doc["phases"]:
            for m in p["modules"]:
                for les in m["lessons"]:
                    if les["id"] == lid:
                        return doc, m, les
        raise RecordNotFoundError()

    async def stored(self, user_id: ObjectId, roadmap_id: ObjectId, lesson_id: str) -> dict[str, Any] | None:
        return await self._lessons.find_one(user_id, {"roadmap_id": roadmap_id, "lesson_id": lesson_id})

    async def content(self, user_id: ObjectId, composite: str) -> r.LessonContentOut:
        doc, module, lesson = await self.locate(user_id, composite)
        stored = await self._lessons.find_one(user_id, {"roadmap_id": doc["_id"], "lesson_id": lesson["id"]})
        if stored is None:
            prompt = LESSON_USER.format(goal=doc["topic"], module=module["title"], lesson=lesson["title"], level=doc["level"],
                                        objectives="; ".join(module["objectives"]) or "n/a", concepts=", ".join(lesson["concepts"]) or "n/a")
            draft = await self._llm.structured(r.LessonContentDraft, [SystemMessage(content=LESSON_SYSTEM), HumanMessage(content=prompt)])
            if not draft.objective or not draft.explanation:
                raise ToolValidationError("I could not write a usable lesson this time. Please try again.")
            body = {**draft.model_dump(exclude={"knowledge_check"}), "knowledge_check": valid_checks(draft)}
            digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
            stored = await self._lessons.insert(user_id, {"roadmap_id": doc["_id"], "lesson_id": lesson["id"], "origin": "generated",
                                                          "content": body, "content_hash": digest})
            if stored is None:  # two requests generated at once: both see the one that won
                stored = await self._lessons.find_one(user_id, {"roadmap_id": doc["_id"], "lesson_id": lesson["id"]})
        assert stored is not None
        c = stored["content"]
        done = await self._roadmaps.completed_keys(user_id, doc["goal_id"])
        checks = [{"number": n, "question": q["question"], "options": [{"key": LETTERS[i], "text": t} for i, t in enumerate(q["options"])]}
                  for n, q in enumerate(c["knowledge_check"], start=1)]
        return r.LessonContentOut(
            id=composite, title=lesson["title"], module=module["title"], roadmap_id=str(doc["_id"]), objective=c["objective"],
            explanation=c["explanation"], why_it_matters=c["why_it_matters"], use_case=c["use_case"], workflow=c["workflow"], steps=c["steps"],
            code_examples=c["code_examples"], expected_output=c["expected_output"], common_errors=c["common_errors"],
            debugging_exercise=c["debugging_exercise"], assignment=c["assignment"], knowledge_check=checks,
            completion_criteria=c["completion_criteria"], completed=lesson_key(lesson["title"]) in done)

    async def complete(self, user_id: ObjectId, composite: str, answers: dict[str, str]) -> r.LessonCompleteOut:
        doc, _, lesson = await self.locate(user_id, composite)
        key = lesson_key(lesson["title"])
        done = await self._roadmaps.completed_keys(user_id, doc["goal_id"])
        results, percent = [], None
        stored = await self._lessons.find_one(user_id, {"roadmap_id": doc["_id"], "lesson_id": lesson["id"]})
        if answers and stored:
            checks = stored["content"]["knowledge_check"]
            for n, q in enumerate(checks, start=1):
                given = answers.get(str(n), "").strip()[:1].upper()
                if not given:
                    continue
                ok = given == LETTERS[q["answer_index"]]
                results.append(r.CheckResult(number=n, your_answer=given, correct=ok, explanation=q.get("explanation", ""),
                                             correct_answer=f"{LETTERS[q['answer_index']]}. {q['options'][q['answer_index']]}"))
            if results:
                percent = round(100 * sum(x.correct for x in results) / len(results), 1)
        already = key in done
        if not already:
            await self._progress.add(user_id, doc["goal_id"], "lesson_completed", "user", {
                "roadmap_id": str(doc["_id"]), "lesson_id": lesson["id"], "title": lesson["title"], "key": key, "check_percent": percent})
            done = done | {key}
        verified = percent is not None and percent >= 70
        pct = self._roadmaps.progress_of(doc, done).percent
        message = ("Already marked complete." if already else f"Marked '{lesson['title']}' complete.") + (
            f" Knowledge check: {percent}%." if percent is not None else " Answer the knowledge check to see how well it landed.")
        return r.LessonCompleteOut(lesson_id=composite, title=lesson["title"], already_completed=already, check_percent=percent,
                                   verified_by_check=verified, check_results=results, roadmap_percent=pct, message=message)


class OverviewService:
    """Numbers for the progress dashboard, all derived from records the user created or completed."""

    def __init__(self, learning_goals: Any, roadmaps: RoadmapService, events: OwnedRepository, assessments: OwnedRepository,
                 profile: ProfileService) -> None:
        self._goals = learning_goals
        self._roadmaps = roadmaps
        self._events = events
        self._assessments = assessments
        self._profile = profile

    async def overview(self, user_id: ObjectId) -> r.OverviewOut:
        now = utcnow()
        events = await self._events.list(user_id, {"origin": "user"}, sort="created_at", direction=-1, limit=1000)
        submitted = await self._assessments.list(user_id, {"status": "submitted"}, limit=200)
        days = {e["created_at"].date() for e in events} | {a["submitted_at"].date() for a in submitted if a.get("submitted_at")}
        cursor, streak = now.date(), 0
        if cursor not in days:
            cursor -= timedelta(days=1)  # today may simply not have happened yet
        while cursor in days:
            streak += 1
            cursor -= timedelta(days=1)
        recent_days = {d for d in days if (now.date() - d).days < 30}
        roadmaps = [x for x in await self._roadmaps.list_all(user_id) if x["status"] == "active"]
        profile = await self._profile.maybe_get(user_id)
        skills = profile.skills if profile else []
        hours = round(sum(float(e["data"].get("hours", 0)) for e in events if e["kind"] == "hours_logged"), 1)
        goals = [{"id": str(g.id), "topic": g.topic, "level": g.level, "priority": g.priority, "target_role": g.target_role}
                 for g in await self._goals.all_active(user_id)]
        recent = [{"kind": e["kind"], "at": e["created_at"], "title": e["data"].get("title")} for e in events[:10]]
        return r.OverviewOut(streak_days=streak, active_days_last_30=len(recent_days), goals=goals, roadmaps=roadmaps,
                             assessments_taken=len(submitted), verified_skills=sum(1 for s in skills if s.get("verified_level")),
                             self_reported_skills=sum(1 for s in skills if not s.get("verified_level")),
                             knowledge_gaps=profile.knowledge_gaps if profile else [], hours_logged=hours, recent=recent)
