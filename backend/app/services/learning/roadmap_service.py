"""Structured, versioned learning roadmaps.

The model drafts phases/modules/lessons; this service validates the structure (ids, prerequisites that point only at earlier
modules, sane durations), computes the skill-gap analysis and the schedule from the user's real profile with fixed rules, and keeps
every version. Completion is never stored on the roadmap: it is derived from what the user recorded as completed, matched by
lesson title, so a newer version automatically inherits progress on lessons it still contains.
"""
import math
from datetime import date
from typing import Any

from bson import ObjectId
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.errors import LearningConflictError, RecordNotFoundError, ToolValidationError
from app.learning.proficiency import LEVELS
from app.learning.safety import normalize
from app.prompts.learning_m4 import ROADMAP_SYSTEM, ROADMAP_USER
from app.repositories.learning_repository import LearningProgressRepository
from app.repositories.owned import OwnedRepository
from app.schemas import learning_roadmap as r
from app.schemas.learning_profile import clean, skill_key
from app.services.learning.profile_service import ProfileService
from app.services.learning_service import LearningService
from app.services.llm_service import LLMProvider
from app.services.refs import is_object_id
from app.utils.time import utcnow

RANK = {lvl: i + 1 for i, lvl in enumerate(LEVELS)}


def lesson_key(title: str) -> str:
    return normalize(title)


def build_structure(draft: r.RoadmapPlanDraft) -> tuple[list[dict[str, Any]], int]:
    """Validated phases with stable ids. Returns (phases, count of prerequisites dropped because they were invalid)."""
    phases: list[dict[str, Any]] = []
    seen_titles: dict[str, int] = {}
    earlier: set[str] = set()
    dropped = m_n = l_n = 0
    for p_n, p in enumerate(draft.phases, start=1):
        modules = []
        for m in p.modules:
            if not m.title or not m.lessons:
                continue
            m_n += 1
            title, n = m.title, seen_titles.get(normalize(m.title), 0)
            seen_titles[normalize(m.title)] = n + 1
            if n:
                title = f"{m.title} ({n + 1})"
            prereqs = []
            for pre in m.prerequisites:
                if normalize(pre) in earlier:
                    prereqs.append(pre)
                else:
                    dropped += 1  # points at itself, a later module or nothing: never trust it
            lessons = []
            for les in m.lessons:
                if not les.title:
                    continue
                l_n += 1
                lessons.append({"id": f"l{l_n}", "title": les.title, "estimated_minutes": les.estimated_minutes, "concepts": les.concepts})
            if not lessons:
                m_n -= 1
                continue
            modules.append({"id": f"m{m_n}", "title": title, "objectives": m.objectives, "prerequisites": prereqs, "lessons": lessons,
                            "exercises": m.exercises, "project": m.project, "completion_criteria": m.completion_criteria})
            earlier.add(normalize(title))
        if modules:
            phases.append({"id": f"p{p_n}", "title": p.title or f"Phase {p_n}", "modules": modules})
    return phases, dropped


def gap_analysis(required: list[dict[str, str]], profile_skills: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_key = {s["key"]: s for s in profile_skills}
    rows = []
    for req in required:
        target = req["target_level"]
        s = by_key.get(skill_key(req["name"]))
        verified, reported = (s or {}).get("verified_level"), (s or {}).get("self_reported_level")
        current, source = (verified, "verified") if verified else (reported, "self_reported") if reported else (None, "none")
        have = RANK.get(current or "", 0)
        if have >= RANK[target]:
            status = "met" if source == "verified" else "met_self_reported"
        else:
            status = "gap"
        rows.append({"skill": req["name"], "target_level": target, "current_level": current, "source": source, "status": status,
                     "steps_to_target": max(0, RANK[target] - have)})
    return rows


def schedule(phases: list[dict[str, Any]], weekly_hours: int | None, target_date: str | None, today: date) -> dict[str, Any]:
    minutes = sum(les["estimated_minutes"] for p in phases for m in p["modules"] for les in m["lessons"])
    hours = round(minutes / 60, 1)
    weeks_needed = math.ceil(hours / weekly_hours) if weekly_hours else None
    weeks_available = fits = None
    note = "Add your weekly study hours to get a schedule." if not weekly_hours else f"About {weeks_needed} week(s) at {weekly_hours}h a week."
    if target_date:
        weeks_available = round(max(0, (date.fromisoformat(target_date[:10]) - today).days) / 7, 1)
        if weeks_needed is not None:
            fits = weeks_needed <= weeks_available
            note += (" That fits before your target date." if fits else
                     f" Your target date leaves {weeks_available} week(s): you would need more hours a week or a later date.")
    return {"total_hours": hours, "weekly_hours": weekly_hours, "weeks_needed": weeks_needed, "weeks_available": weeks_available,
            "fits_target": fits, "note": note}


class RoadmapService:
    def __init__(self, roadmaps: OwnedRepository, progress: LearningProgressRepository, learning: LearningService, profile: ProfileService,
                 llm: LLMProvider) -> None:
        self._roadmaps = roadmaps
        self._progress = progress
        self._learning = learning
        self._profile = profile
        self._llm = llm

    # ------------------------------------------------------------------ generate
    async def generate(self, user_id: ObjectId, goal_ref: str, level: str | None = None) -> dict[str, Any]:
        goal = await self._learning.resolve_goal(user_id, goal_ref)
        profile = await self._profile.maybe_get(user_id)
        skills = profile.skills if profile else []
        level = level or goal.level or "beginner"
        skill_lines = "\n".join(f"- {s['name']}: {s['verified_level'] + ' (V)' if s.get('verified_level') else (s.get('self_reported_level') or 'level not stated') + ' (S)'}"
                                for s in skills) or "(none recorded)"
        gap_lines = "\n".join(f"- {g['skill']}: {g['topic']} (score {round(g['score'] * 100)}%)" for g in (profile.knowledge_gaps if profile else [])) or "(none)"
        hours = goal.hours_per_week or (profile.preferences.get("hours_per_week") if profile else None)
        prompt = ROADMAP_USER.format(topic=goal.topic, level=level, role=goal.target_role or "not stated", hours=hours or "unspecified",
                                     target=goal.target_date or "none", today=utcnow().date().isoformat(), skills=skill_lines, gaps=gap_lines)
        draft = await self._llm.structured(r.RoadmapPlanDraft, [SystemMessage(content=ROADMAP_SYSTEM), HumanMessage(content=prompt)])
        phases, dropped = build_structure(draft)
        modules = [m for p in phases for m in p["modules"]]
        if len(modules) < 2 or sum(len(m["lessons"]) for m in modules) < 3:
            raise ToolValidationError("I could not build a usable roadmap this time. Please try again.")
        required = [{"name": s.name, "target_level": s.target_level} for s in draft.required_skills if s.name][:15]
        if not required:
            required = [{"name": goal.topic, "target_level": level if level in RANK else "intermediate"}]

        latest = await self._roadmaps.find_one(user_id, {"goal_id": goal.id}, newest=True)
        version = (latest["version"] + 1) if latest else 1
        doc = await self._roadmaps.insert(user_id, {
            "goal_id": goal.id, "topic": goal.topic, "version": version, "status": "active", "level": level, "summary": draft.summary,
            "required_skills": required, "gap_analysis": gap_analysis(required, skills), "phases": phases,
            "schedule": schedule(phases, hours, goal.target_date, utcnow().date()), "notes": "", "skipped": [],
            "supersedes": latest["_id"] if latest else None, "origin": "generated", "dropped_prerequisites": dropped})
        if doc is None:
            raise LearningConflictError()  # a concurrent generation took this version number
        if latest and latest.get("status") == "active":
            await self._roadmaps.set(user_id, latest["_id"], {"status": "superseded"})
        return doc

    # ------------------------------------------------------------------ read
    async def get(self, user_id: ObjectId, ref: str) -> dict[str, Any]:
        doc = await self._roadmaps.get(user_id, ObjectId(ref.strip())) if is_object_id(ref) else None
        if doc is None:
            raise RecordNotFoundError()
        return doc

    async def list_all(self, user_id: ObjectId, goal: str | None = None) -> list[dict[str, Any]]:
        query: dict[str, Any] = {}
        if goal:
            query["goal_id"] = (await self._learning.resolve_goal(user_id, goal)).id
        docs = await self._roadmaps.list(user_id, query, limit=50)
        out = []
        for d in docs:
            done = await self.completed_keys(user_id, d["goal_id"])
            out.append({"id": str(d["_id"]), "goal_id": str(d["goal_id"]), "topic": d["topic"], "version": d["version"], "status": d["status"],
                        "level": d["level"], "percent": self.progress_of(d, done).percent, "created_at": d["created_at"]})
        return out

    async def completed_keys(self, user_id: ObjectId, goal_id: ObjectId) -> set[str]:
        events = await self._progress.events(user_id, goal_id, "lesson_completed")
        return {e.data["key"] for e in events if e.data.get("key")}

    @staticmethod
    def progress_of(doc: dict[str, Any], done: set[str]) -> r.RoadmapProgress:
        skipped = set(doc.get("skipped", []))
        lessons = [(m, les) for p in doc["phases"] for m in p["modules"] for les in m["lessons"]]
        active = [(m, les) for m, les in lessons if les["id"] not in skipped]
        finished = [x for x in active if lesson_key(x[1]["title"]) in done]
        modules_active = {m["id"] for m, _ in active}
        modules_done = sum(1 for mid in modules_active if all(lesson_key(les["title"]) in done for m, les in active if m["id"] == mid))
        pct = round(100 * len(finished) / len(active), 1) if active else 0.0
        return r.RoadmapProgress(lessons_total=len(lessons), lessons_done=len(finished), lessons_skipped=len(lessons) - len(active),
                                 modules_done=modules_done, modules_total=len(modules_active), percent=pct)

    def view(self, doc: dict[str, Any], done: set[str]) -> r.RoadmapV2Out:
        skipped, rid = set(doc.get("skipped", [])), str(doc["_id"])
        phases = []
        for p in doc["phases"]:
            modules = []
            for m in p["modules"]:
                lessons = [r.LessonRef(id=f"{rid}:{x['id']}", title=x["title"], estimated_minutes=x["estimated_minutes"], concepts=x["concepts"],
                                       completed=lesson_key(x["title"]) in done, skipped=x["id"] in skipped) for x in m["lessons"]]
                live = [x for x in lessons if not x.skipped]
                modules.append(r.ModuleOut(id=m["id"], title=m["title"], objectives=m["objectives"], prerequisites=m["prerequisites"], lessons=lessons,
                                           exercises=m["exercises"], project=m["project"], completion_criteria=m["completion_criteria"],
                                           completed=bool(live) and all(x.completed for x in live)))
            phases.append(r.PhaseOut(id=p["id"], title=p["title"], modules=modules))
        return r.RoadmapV2Out(
            id=rid, goal_id=str(doc["goal_id"]), topic=doc["topic"], version=doc["version"], status=doc["status"], level=doc["level"],
            summary=doc["summary"], required_skills=doc["required_skills"], gap_analysis=[r.GapRow(**g) for g in doc["gap_analysis"]], phases=phases,
            schedule=r.ScheduleOut(**doc["schedule"]), progress=self.progress_of(doc, done), notes=doc.get("notes", ""),
            supersedes=str(doc["supersedes"]) if doc.get("supersedes") else None, origin=doc.get("origin", "generated"), created_at=doc["created_at"])

    async def view_by_id(self, user_id: ObjectId, ref: str) -> r.RoadmapV2Out:
        doc = await self.get(user_id, ref)
        return self.view(doc, await self.completed_keys(user_id, doc["goal_id"]))

    # ------------------------------------------------------------------ edit
    async def patch(self, user_id: ObjectId, ref: str, data: r.RoadmapPatchIn) -> r.RoadmapV2Out:
        doc = await self.get(user_id, ref)
        valid = {x["id"] for p in doc["phases"] for m in p["modules"] for x in m["lessons"]}
        bad = [i.split(":")[-1] for i in [*data.skip_lessons, *data.unskip_lessons] if i.split(":")[-1] not in valid]
        if bad:
            raise ToolValidationError(f"This roadmap has no lesson {', '.join(bad[:3])}.")
        fields: dict[str, Any] = {}
        skipped = set(doc.get("skipped", []))
        skipped |= {i.split(":")[-1] for i in data.skip_lessons}
        skipped -= {i.split(":")[-1] for i in data.unskip_lessons}
        if skipped != set(doc.get("skipped", [])):
            fields["skipped"] = sorted(skipped)
        if data.notes is not None:
            fields["notes"] = clean(data.notes)
        if data.archived is not None:
            if doc["status"] == "superseded":
                raise ToolValidationError("An older version cannot be archived or reopened. Work on the newest version.")
            fields["status"] = "archived" if data.archived else "active"
        if fields:
            await self._roadmaps.set(user_id, doc["_id"], fields)
        return await self.view_by_id(user_id, ref)
