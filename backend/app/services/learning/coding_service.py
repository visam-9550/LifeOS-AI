"""Coding mentor and project-based learning.

Code is READ, never run here. An optional `CodeExecutor` (a separate sandbox or a trusted provider) can be plugged in; until one is,
every response says `executed: false` and suggested tests are only suggestions. A result is reported as executed only when an
executor actually returned one.
"""
from typing import Any, Protocol

from bson import ObjectId
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.errors import RecordNotFoundError, SensitiveDataError, ToolValidationError
from app.learning.safety import quote_is_real
from app.prompts.learning_m4 import CODE_REVIEW_SYSTEM, PROJECT_REVIEW_SYSTEM, PROJECT_SYSTEM
from app.repositories.owned import OwnedRepository
from app.schemas import learning_coding as c
from app.services.learning.profile_service import ProfileService
from app.services.learning_service import LearningService
from app.services.llm_service import LLMProvider
from app.services.refs import is_object_id
from app.utils.sensitive import sensitive_reason
from app.utils.time import utcnow

NOT_RUN = "Reviewed by reading the code. It was NOT run or tested here: run the suggested tests yourself to confirm."
STATUSES = ("todo", "in_progress", "done")


class CodeExecutor(Protocol):
    """Plug-in point for a real sandbox (separate container, or a trusted judge service). Never run user code in this process."""

    async def run(self, language: str, code: str, tests: list[dict[str, str]]) -> dict[str, Any] | None: ...


def _reject_secrets(text: str) -> None:
    reason = sensitive_reason(text)
    if reason:
        raise SensitiveDataError(f"Your submission contains what looks like a {reason}. Remove it and try again.")


def validate_review(draft: c.CodeReviewDraft, code: str) -> dict[str, Any]:
    lines = max(1, len(code.splitlines()))
    scores, seen = [], set()
    for d in draft.scores:
        if d.category in c.CATEGORIES and d.category not in seen and d.score is not None:
            seen.add(d.category)
            scores.append({"category": d.category, "score": max(0, min(5, d.score)), "reason": d.reason})
    findings = []
    for f in draft.findings:
        if f.category not in c.CATEGORIES or not f.message:
            continue
        findings.append({"category": f.category, "severity": f.severity if f.severity in c.SEVERITIES else "info",
                         "line": f.line if f.line and 1 <= f.line <= lines else None, "message": f.message, "suggestion": f.suggestion})
    tests = [{"name": t.name or f"case {n}", "input": t.input, "expected": t.expected} for n, t in enumerate(draft.suggested_tests, 1) if t.input or t.expected]
    overall = round(sum(s["score"] for s in scores) / len(scores), 2) if scores else None
    return {"summary": draft.summary, "scores": scores, "overall": overall, "findings": findings[:20], "tests": tests[:8],
            "complexity": {"time": draft.complexity.time, "space": draft.complexity.space, "notes": draft.complexity.notes},
            "hints": draft.hints[:6], "refactoring": draft.refactoring[:6]}


class CodingService:
    def __init__(self, submissions: OwnedRepository, projects: OwnedRepository, learning: LearningService, profile: ProfileService, llm: LLMProvider,
                 executor: CodeExecutor | None = None) -> None:
        self._subs = submissions
        self._projects = projects
        self._learning = learning
        self._profile = profile
        self._llm = llm
        self._executor = executor

    # ------------------------------------------------------------------ code review
    async def review(self, user_id: ObjectId, data: c.CodeReviewIn) -> c.CodeReviewOut:
        _reject_secrets(data.code)
        prompt = (f"Language: {data.language or 'not stated'}\nTask: {data.task or 'not stated'}\nFocus: {data.focus or 'all categories'}\n"
                  f"The code has {len(data.code.splitlines())} lines; use those line numbers.\n<code>\n{data.code}\n</code>")
        draft = await self._llm.structured(c.CodeReviewDraft, [SystemMessage(content=CODE_REVIEW_SYSTEM), HumanMessage(content=prompt)])
        review = validate_review(draft, data.code)
        execution = None
        if self._executor is not None:  # only a real result may ever be reported
            execution = await self._executor.run(data.language, data.code, review["tests"])
        doc = await self._subs.insert(user_id, {"language": data.language, "code": data.code, "task": data.task, "review": review,
                                                "executed": execution is not None, "execution": execution, "origin": "generated"})
        assert doc is not None
        return self.review_out(doc)

    @staticmethod
    def review_out(doc: dict[str, Any]) -> c.CodeReviewOut:
        r = doc["review"]
        executed = bool(doc.get("executed"))
        return c.CodeReviewOut(
            id=str(doc["_id"]), language=doc.get("language", ""), summary=r["summary"], scores=[c.DimensionOut(**s) for s in r["scores"]],
            overall=r["overall"], findings=[c.FindingOut(**f) for f in r["findings"]], complexity=r["complexity"], suggested_tests=r["tests"],
            hints=r["hints"], refactoring=r["refactoring"], executed=executed, execution=doc.get("execution") if executed else None,
            note=("A sandbox ran the suggested tests: see `execution` for the actual result. The review itself is still a reading of the code."
                  if executed else NOT_RUN),
            created_at=doc["created_at"])

    async def get_review(self, user_id: ObjectId, ref: str) -> c.CodeReviewOut:
        doc = await self._subs.get(user_id, ObjectId(ref)) if is_object_id(ref) else None
        if doc is None:
            raise RecordNotFoundError()
        return self.review_out(doc)

    async def list_reviews(self, user_id: ObjectId) -> list[dict[str, Any]]:
        docs = await self._subs.list(user_id, limit=30)
        return [{"id": str(d["_id"]), "language": d.get("language", ""), "overall": d["review"]["overall"], "summary": d["review"]["summary"][:140],
                 "executed": bool(d.get("executed")), "created_at": d["created_at"]} for d in docs]

    # ------------------------------------------------------------------ projects
    async def create_project(self, user_id: ObjectId, data: c.ProjectCreateIn) -> dict[str, Any]:
        goal_id = None
        if data.goal:
            goal_id = (await self._learning.resolve_goal(user_id, data.goal)).id
        profile = await self._profile.maybe_get(user_id)
        skills = ", ".join(s["name"] + (f" ({s['verified_level']}, verified)" if s.get("verified_level") else f" ({s.get('self_reported_level') or 'level not stated'}, self-reported)")
                           for s in (profile.skills if profile else [])[:20]) or "none recorded"
        prompt = f"Topic: {data.topic}\nLevel: {data.level}\nLearner skills: {skills}"
        draft = await self._llm.structured(c.ProjectDraft, [SystemMessage(content=PROJECT_SYSTEM), HumanMessage(content=prompt)])
        milestones = [{"id": f"ms{n}", "title": m.title, "tasks": m.tasks, "deliverable": m.deliverable, "status": "todo", "notes": "", "reviews": []}
                      for n, m in enumerate((m for m in draft.milestones if m.title and m.tasks), start=1)]
        if not draft.title or not draft.problem_statement or len(milestones) < 3 or not draft.requirements:
            raise ToolValidationError("I could not build a usable project plan this time. Please try again.")
        doc = await self._projects.insert(user_id, {
            "title": draft.title, "topic": data.topic, "level": data.level, "goal_id": goal_id, "problem_statement": draft.problem_statement,
            "learning_outcomes": draft.learning_outcomes, "prerequisites": draft.prerequisites, "tech_stack": draft.tech_stack,
            "requirements": draft.requirements, "architecture": draft.architecture, "milestones": milestones,
            "code_examples": [x.model_dump() for x in draft.code_examples if x.code], "testing": draft.testing, "deployment": draft.deployment,
            "evaluation_criteria": draft.evaluation_criteria, "origin": "generated"})
        assert doc is not None
        return doc

    @staticmethod
    def project_out(d: dict[str, Any]) -> c.ProjectOut:
        ms = d["milestones"]
        done = sum(1 for m in ms if m["status"] == "done")
        return c.ProjectOut(
            id=str(d["_id"]), title=d["title"], level=d["level"], topic=d["topic"], problem_statement=d["problem_statement"],
            learning_outcomes=d["learning_outcomes"], prerequisites=d["prerequisites"], tech_stack=d["tech_stack"], requirements=d["requirements"],
            architecture=d["architecture"], code_examples=d["code_examples"], testing=d["testing"], deployment=d["deployment"],
            evaluation_criteria=d["evaluation_criteria"], created_at=d["created_at"], milestones_done=done,
            progress_percent=round(100 * done / len(ms), 1) if ms else 0.0,
            milestones=[c.ProjectMilestoneOut(id=m["id"], title=m["title"], tasks=m["tasks"], deliverable=m["deliverable"], status=m["status"],
                                              notes=m.get("notes", ""), reviews=len(m.get("reviews", []))) for m in ms])

    async def get_project(self, user_id: ObjectId, ref: str) -> dict[str, Any]:
        doc = await self._projects.get(user_id, ObjectId(ref)) if is_object_id(ref) else None
        if doc is None:
            raise RecordNotFoundError()
        return doc

    async def list_projects(self, user_id: ObjectId) -> list[c.ProjectOut]:
        return [self.project_out(d) for d in await self._projects.list(user_id, limit=50)]

    async def patch_milestone(self, user_id: ObjectId, ref: str, milestone_id: str, data: c.MilestonePatchIn) -> c.ProjectOut:
        doc = await self.get_project(user_id, ref)
        ms = [dict(m) for m in doc["milestones"]]
        target = next((m for m in ms if m["id"] == milestone_id), None)
        if target is None:
            raise RecordNotFoundError()
        if data.status is not None:
            if data.status not in STATUSES:
                raise ToolValidationError("Status must be todo, in_progress or done.")
            target["status"] = data.status
        if data.notes is not None:
            target["notes"] = " ".join(data.notes.split())
        if not await self._projects.set(user_id, doc["_id"], {"milestones": ms}, expect={"updated_at": doc["updated_at"]}):
            raise ToolValidationError("That project changed at the same time. Please try again.")
        return self.project_out(await self.get_project(user_id, ref))

    async def review_milestone(self, user_id: ObjectId, ref: str, milestone_id: str, data: c.MilestoneReviewIn) -> c.MilestoneReviewOut:
        doc = await self.get_project(user_id, ref)
        milestone = next((m for m in doc["milestones"] if m["id"] == milestone_id), None)
        if milestone is None:
            raise RecordNotFoundError()
        _reject_secrets(data.submission + "\n" + (data.code or ""))
        prompt = (f"Project: {doc['title']}\nMilestone: {milestone['title']}\nDeliverable expected: {milestone['deliverable']}\nTasks: "
                  + "; ".join(milestone["tasks"]) + f"\n<answer>\n{data.submission}\n</answer>\n<code>\n{data.code or '(no code submitted)'}\n</code>")
        draft = await self._llm.structured(c.ProjectReviewDraft, [SystemMessage(content=PROJECT_REVIEW_SYSTEM), HumanMessage(content=prompt)])
        source = data.submission + "\n" + (data.code or "")

        def lines(items: list[c.ReviewItemDraft]) -> list[c.ReviewLineOut]:
            return [c.ReviewLineOut(text=i.text, quote=i.quote if quote_is_real(i.quote, source) else "", quote_verified=quote_is_real(i.quote, source))
                    for i in items if i.text][:8]

        out = c.MilestoneReviewOut(milestone_id=milestone_id, done_well=lines(draft.done_well), missing=lines(draft.missing), bugs=lines(draft.bugs),
                                   next_steps=draft.next_steps[:6])
        ms = [dict(m) for m in doc["milestones"]]
        for m in ms:
            if m["id"] == milestone_id:
                m["reviews"] = [*m.get("reviews", []), {"at": utcnow(), "summary": (out.done_well[0].text if out.done_well else "")[:200]}][-10:]
        await self._projects.set(user_id, doc["_id"], {"milestones": ms})
        return out
