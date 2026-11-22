"""Career mentor: role requirements, estimated skill alignment, a role roadmap, resume review and job-description analysis.

Alignment and roadmap steps are computed by fixed rules from the user's recorded skills (verified counts fully, self-reported half).
The model only reads text the user pasted; every point it makes must quote that text or it is dropped. Nothing predicts hiring,
salary or placement.
"""
from typing import Any

from bson import ObjectId
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.errors import RecordNotFoundError, SensitiveDataError, ToolValidationError
from app.learning import roles as R
from app.learning.safety import normalize, quote_is_real, redact_contact_details
from app.prompts.learning_m4 import JOB_SYSTEM, RESUME_SYSTEM
from app.repositories.owned import OwnedRepository
from app.schemas import learning_career as k
from app.schemas.learning import GoalCreateIn
from app.schemas.learning_profile import skill_key
from app.services.learning.profile_service import ProfileService
from app.services.learning_service import LearningService
from app.services.llm_service import LLMProvider
from app.utils.sensitive import sensitive_reason
from app.utils.time import utcnow


class CareerService:
    def __init__(self, careers: OwnedRepository, profile: ProfileService, learning: LearningService, llm: LLMProvider) -> None:
        self._careers = careers
        self._profile = profile
        self._learning = learning
        self._llm = llm

    async def _career(self, user_id: ObjectId) -> dict[str, Any]:
        doc = await self._careers.find_one(user_id)
        if doc is None:
            doc = await self._careers.insert(user_id, {"custom_roles": [], "history": [], "reviews": []}) or await self._careers.find_one(user_id)
        assert doc is not None
        return doc

    async def _skills(self, user_id: ObjectId) -> list[dict[str, Any]]:
        profile = await self._profile.maybe_get(user_id)
        return profile.skills if profile else []

    async def _role(self, user_id: ObjectId, name: str) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
        career = await self._career(user_id)
        found = R.find_role(name, career["custom_roles"])
        if found is None:
            raise RecordNotFoundError(f"I do not have a role called '{name}'. See the list of roles, or define your own.")
        return found[0], found[1], career

    async def resolve_role(self, user_id: ObjectId, name: str) -> tuple[str, list[dict[str, Any]]]:
        resolved, reqs, _ = await self._role(user_id, name)
        return resolved, reqs

    # ------------------------------------------------------------------ roles
    async def roles(self, user_id: ObjectId) -> list[k.RoleOut]:
        career = await self._career(user_id)
        custom = {c["name"] for c in career["custom_roles"]}
        return [k.RoleOut(name=n, custom=n in custom, requirements=reqs) for n, reqs in R.all_roles(career["custom_roles"]).items()]

    async def add_custom_role(self, user_id: ObjectId, data: k.CustomRoleIn) -> list[k.RoleOut]:
        career = await self._career(user_id)
        if normalize(data.name) in {normalize(n) for n in R.DEFAULT_ROLES}:
            raise ToolValidationError("That name is already a built-in role. Pick another name.")
        entry = {"name": data.name, "requirements": [{"name": r.name, "level": r.level, "weight": r.weight,
                                                      "aliases": [normalize(a) for a in r.aliases]} for r in data.requirements]}
        others = [c for c in career["custom_roles"] if normalize(c["name"]) != normalize(data.name)]
        if len(others) >= 10:
            raise ToolValidationError("You can define up to 10 custom roles.")
        await self._careers.set(user_id, career["_id"], {"custom_roles": [*others, entry]})
        return await self.roles(user_id)

    async def delete_custom_role(self, user_id: ObjectId, name: str) -> None:
        career = await self._career(user_id)
        kept = [c for c in career["custom_roles"] if normalize(c["name"]) != normalize(name)]
        if len(kept) == len(career["custom_roles"]):
            raise RecordNotFoundError()
        await self._careers.set(user_id, career["_id"], {"custom_roles": kept})

    # ------------------------------------------------------------------ alignment / roadmap
    async def alignment(self, user_id: ObjectId, role: str) -> k.AlignmentOut:
        name, reqs, career = await self._role(user_id, role)
        result = R.alignment(reqs, await self._skills(user_id))
        previous = next((h for h in reversed(career["history"]) if h["role"] == name), None)
        changed = round(result["alignment_percent"] - previous["alignment_percent"], 1) if previous else None
        if previous is None or changed != 0 or previous.get("verified_percent") != result["verified_percent"]:
            snapshot = {"at": utcnow(), "role": name, "alignment_percent": result["alignment_percent"], "verified_percent": result["verified_percent"]}
            await self._careers.set(user_id, career["_id"], {"history": [*career["history"], snapshot][-100:]})
        return k.AlignmentOut(role=name, alignment_percent=result["alignment_percent"], verified_percent=result["verified_percent"], met=result["met"],
                              total=result["total"], requirements=result["requirements"], changed_since_last=changed, disclaimer=result["disclaimer"],
                              computed_at=utcnow())

    async def roadmap(self, user_id: ObjectId, role: str) -> k.CareerRoadmapOut:
        name, reqs, career = await self._role(user_id, role)
        result = R.alignment(reqs, await self._skills(user_id))
        steps = [k.CareerStepOut(requirement=s["requirement"], action=s["action"], from_level=s["from_level"], to_level=s["to_level"], why=s["why"],
                                 priority=s["priority"]) for s in R.roadmap_steps(result)]
        history = [h for h in career["history"] if h["role"] == name][-20:]
        return k.CareerRoadmapOut(role=name, alignment_percent=result["alignment_percent"], steps=steps, history=history, disclaimer=result["disclaimer"])

    async def create_goals(self, user_id: ObjectId, data: k.GoalsFromRoadmapIn) -> list[dict[str, Any]]:
        """A deliberate user action: turns chosen roadmap steps into learning goals (existing goals with the same topic are not duplicated)."""
        name, reqs, _ = await self._role(user_id, data.role)
        by_name = {normalize(r["name"]): r for r in reqs}
        existing = {normalize(g.topic) for g in await self._learning.list_goals(user_id)}
        out = []
        for wanted in data.skills:
            req = by_name.get(normalize(wanted))
            if req is None:
                raise ToolValidationError(f"'{wanted}' is not a requirement of {name}.")
            if normalize(req["name"]) in existing:
                continue
            g = await self._learning.create_goal(user_id, GoalCreateIn(topic=req["name"], level=req["level"], target_role=name, skills=[req["name"]]))
            out.append({"id": str(g.id), "topic": g.topic, "level": g.level, "target_role": g.target_role})
        return out

    # ------------------------------------------------------------------ resume review
    async def resume_review(self, user_id: ObjectId, data: k.ResumeReviewIn) -> k.ResumeReviewOut:
        reason = sensitive_reason(data.text)
        if reason:
            raise SensitiveDataError(f"Your resume text contains what looks like a {reason}. Remove it and try again.")
        name, reqs, career = await self._role(user_id, data.role)
        text = redact_contact_details(data.text)
        needs = "; ".join(f"{r['name']} ({r['level']})" for r in reqs)
        prompt = f"Target role: {name}\nRole requirements: {needs}\n<resume>\n{text}\n</resume>"
        draft = await self._llm.structured(k.ResumeDraft, [SystemMessage(content=RESUME_SYSTEM), HumanMessage(content=prompt)])
        dropped = 0

        def points(items: list[k.PointDraft]) -> list[k.PointOut]:
            nonlocal dropped
            out = []
            for p in items:
                if p.point and quote_is_real(p.quote, text):
                    out.append(k.PointOut(point=p.point, quote=p.quote, suggestion=p.suggestion))
                else:
                    dropped += 1  # not tied to the resume text: not shown
            return out[:8]

        strengths, weaknesses = points(draft.strengths), points(draft.weaknesses)
        align = R.alignment(reqs, await self._skills(user_id))["alignment_percent"]
        review = {"at": utcnow(), "role": name, "summary": draft.summary[:200], "strengths": len(strengths), "weaknesses": len(weaknesses)}
        await self._careers.set(user_id, career["_id"], {"reviews": [*career.get("reviews", []), review][-20:]})
        return k.ResumeReviewOut(role=name, summary=draft.summary, strengths=strengths, weaknesses=weaknesses, suggestions=draft.suggestions[:8],
                                 missing_for_role=draft.missing_for_role[:8], alignment_percent=align, dropped_unsupported=dropped)

    # ------------------------------------------------------------------ job description analysis
    async def job_analysis(self, user_id: ObjectId, data: k.JobAnalysisIn) -> k.JobAnalysisOut:
        draft = await self._llm.structured(k.JobDraft, [SystemMessage(content=JOB_SYSTEM), HumanMessage(content=f"<job_description>\n{data.text}\n</job_description>")])
        skills = await self._skills(user_id)

        def match(name: str) -> dict[str, Any]:
            n = normalize(name)
            best = {"skill": name, "status": "missing", "level": None}
            for s in skills:
                if s["key"] == n or n in s["key"] or s["key"] in n:
                    if s.get("verified_level"):
                        return {"skill": name, "status": "verified", "level": s["verified_level"]}
                    best = {"skill": name, "status": "self_reported", "level": s.get("self_reported_level")}
            return best

        required = [match(n) for n in dict.fromkeys(draft.required_skills)][:25]
        preferred = [match(n) for n in dict.fromkeys(draft.preferred_skills)][:25]
        if not required and not preferred:
            raise ToolValidationError("I could not find any skills in that text. Paste the full job description.")
        credit = {"verified": 1.0, "self_reported": 0.5, "missing": 0.0}
        rows = required + preferred
        coverage = round(100 * sum(credit[r["status"]] for r in rows) / len(rows), 1)
        role_pct = None
        if data.role:
            _, reqs, _ = await self._role(user_id, data.role)
            role_pct = R.alignment(reqs, skills)["alignment_percent"]
        return k.JobAnalysisOut(title=draft.title, seniority=draft.seniority, required=required, preferred=preferred,
                                responsibilities=draft.responsibilities[:10], coverage_percent=coverage, role_alignment_percent=role_pct)
