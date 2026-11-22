"""Learning business logic. Generated content (roadmaps, quizzes) never counts as progress; only user events do."""
import re
from typing import Any

from bson import ObjectId

from app.core.errors import RecordNotFoundError, ToolValidationError
from app.models.learning import LearningEvent, LearningGoal
from app.repositories.learning_repository import LearningGoalRepository, LearningProgressRepository
from app.schemas import learning as s
from app.services.learning_content import LearningContentGenerator
from app.services.refs import choose_one, is_object_id
from app.utils.time import utcnow

LETTERS = "ABCD"
DEFAULT_HOURS_PER_WEEK = 5


class LearningService:
    def __init__(self, goals: LearningGoalRepository, progress: LearningProgressRepository,
                 generator: LearningContentGenerator) -> None:
        self._goals = goals
        self._progress = progress
        self._generator = generator

    # ------------------------------------------------------------------ goals
    async def create_goal(self, user_id: ObjectId, data: s.GoalCreateIn) -> LearningGoal:
        return await self._goals.create(user_id, {"topic": data.topic, "level": data.level, "hours_per_week": data.hours_per_week,
                                                  "target_date": data.target_date[:10] if data.target_date else None,
                                                  "target_role": data.target_role, "skills": data.skills, "priority": data.priority})

    async def update_goal(self, user_id: ObjectId, data: s.GoalPatchIn) -> LearningGoal:
        """Change only what was sent. Archived/completed goals are still found by id so they can be reopened."""
        ref = data.goal
        if is_object_id(ref):
            goal = await self._goals.get(user_id, ObjectId(ref.strip()))
            if goal is None:
                raise RecordNotFoundError()
        else:
            goal = choose_one(await self._goals.find_by_topic(user_id, ref), ref, "learning goal", lambda g: g.topic)
        fields: dict[str, Any] = {}
        sent = data.model_fields_set
        for name in ("topic", "level", "hours_per_week", "target_role", "skills", "priority", "status"):
            if name in sent and getattr(data, name) is not None and getattr(data, name) != getattr(goal, name):
                fields[name] = getattr(data, name)
        if "target_role" in sent and data.target_role is not None and not data.target_role.strip():
            fields.pop("target_role", None)  # an empty value means "clear the role", never a stored empty string
            if goal.target_role is not None:
                fields["target_role"] = None
        if data.clear_target_date and data.target_date is not None:
            raise ToolValidationError("Set or clear the target date, not both.")
        if data.clear_target_date and goal.target_date is not None:
            fields["target_date"] = None
        elif data.target_date and data.target_date[:10] != goal.target_date:
            fields["target_date"] = data.target_date[:10]
        if not fields:
            return goal
        updated = await self._goals.set_fields(user_id, goal.id, fields)
        if updated is None:
            raise RecordNotFoundError()
        return updated

    async def list_goals(self, user_id: ObjectId) -> list[LearningGoal]:
        return await self._goals.all_active(user_id)

    async def resolve_goal(self, user_id: ObjectId, ref: str) -> LearningGoal:
        if is_object_id(ref):
            found = await self._goals.get(user_id, ObjectId(ref.strip()))
            return choose_one([found] if found and found.status == "active" else [], ref, "learning goal", lambda g: g.topic)
        return choose_one(await self._goals.find_by_topic(user_id, ref), ref, "learning goal", lambda g: g.topic)

    # ------------------------------------------------------------------ roadmap / study plan (generated / derived)
    async def generate_roadmap(self, user_id: ObjectId, ref: str, replace: bool = False) -> LearningGoal:
        goal = await self.resolve_goal(user_id, ref)
        if goal.roadmap is not None:
            if not replace:
                raise ToolValidationError(f"'{goal.topic}' already has a roadmap. Ask me to replace it if you want a new one.")
            if await self._progress.events(user_id, goal.id, "lesson_completed", limit=1):
                raise ToolValidationError("This goal already has completed lessons recorded against its roadmap, so it can't be replaced.")
        draft = await self._generator.roadmap(topic=goal.topic, level=goal.level, hours_per_week=goal.hours_per_week,
                                              target_date=goal.target_date)
        milestones = [{"id": f"m{n}", "title": " ".join(m.title.split()), "description": " ".join(m.description.split()),
                       "estimated_hours": m.estimated_hours} for n, m in enumerate(draft.milestones, start=1)]
        updated = await self._goals.set_fields(user_id, goal.id, {
            "roadmap": {"origin": "generated", "generated_at": utcnow(), "milestones": milestones}, "study_plan": None})
        assert updated is not None
        return updated

    async def create_study_plan(self, user_id: ObjectId, ref: str, hours_per_week: int | None) -> LearningGoal:
        """Arithmetic over the roadmap (no new content): fills each week up to the weekly hour budget, in roadmap order."""
        goal = await self.resolve_goal(user_id, ref)
        if goal.roadmap is None:
            raise ToolValidationError(f"'{goal.topic}' has no roadmap yet. Generate a roadmap first.")
        budget = hours_per_week or goal.hours_per_week or DEFAULT_HOURS_PER_WEEK
        weeks: list[dict[str, Any]] = []
        week: dict[str, Any] = {"week": 1, "items": [], "hours": 0}
        for m in goal.roadmap["milestones"]:
            remaining = m["estimated_hours"]
            while remaining > 0:
                room = budget - week["hours"]
                if room == 0:
                    weeks.append(week)
                    week = {"week": len(weeks) + 1, "items": [], "hours": 0}
                    room = budget
                chunk = min(room, remaining)
                week["items"].append({"milestone": m["title"], "hours": chunk})
                week["hours"] += chunk
                remaining -= chunk
        if week["items"]:
            weeks.append(week)
        updated = await self._goals.set_fields(user_id, goal.id, {"study_plan": {
            "origin": "derived", "hours_per_week": budget, "total_weeks": len(weeks), "weeks": weeks, "created_at": utcnow()}})
        assert updated is not None
        return updated

    # ------------------------------------------------------------------ user progress
    async def log_hours(self, user_id: ObjectId, ref: str, hours: float) -> tuple[LearningGoal, float]:
        goal = await self.resolve_goal(user_id, ref)
        await self._progress.add(user_id, goal.id, "hours_logged", "user", {"hours": hours})
        return goal, await self._total_hours(user_id, goal.id)

    async def complete_lesson(self, user_id: ObjectId, ref: str, lesson: str) -> tuple[LearningGoal, s.LessonOut]:
        goal = await self.resolve_goal(user_id, ref)
        milestones = (goal.roadmap or {}).get("milestones", [])
        match = None
        if milestones:
            wanted = lesson.strip().lower()
            by_id = [m for m in milestones if m["id"] == wanted]
            found = by_id or [m for m in milestones if wanted in m["title"].lower()]
            if found:
                match = choose_one(found, lesson, "milestone", lambda m: m["title"])
        done = {e.data.get("milestone_id") for e in await self._progress.events(user_id, goal.id, "lesson_completed")}
        if match is not None and match["id"] in done:
            return goal, await self._lesson_out(user_id, goal, match["title"], match["id"], False, already=True)
        await self._progress.add(user_id, goal.id, "lesson_completed", "user", {
            "milestone_id": match["id"] if match else None, "title": match["title"] if match else " ".join(lesson.split())})
        return goal, await self._lesson_out(user_id, goal, match["title"] if match else " ".join(lesson.split()),
                                            match["id"] if match else None, match is None, already=False)

    async def progress(self, user_id: ObjectId, ref: str | None) -> list[s.GoalProgress]:
        goals = [await self.resolve_goal(user_id, ref)] if ref else await self._goals.all_active(user_id)
        return [await self._goal_progress(user_id, g) for g in goals]

    # ------------------------------------------------------------------ quizzes
    async def create_quiz(self, user_id: ObjectId, ref: str, count: int, focus: str | None) -> tuple[LearningGoal, LearningEvent]:
        goal = await self.resolve_goal(user_id, ref)
        titles = [m["title"] for m in (goal.roadmap or {}).get("milestones", [])]
        draft = await self._generator.quiz(topic=goal.topic, focus=focus, milestones=titles, count=count)
        if len(draft.questions) != count:  # the model must deliver what was asked for
            raise ToolValidationError("The generated quiz didn't have the requested number of questions. Please try again.")
        questions = [{"text": " ".join(q.text.split()), "options": [" ".join(o.split()) for o in q.options],
                      "answer_index": q.answer_index} for q in draft.questions]
        event = await self._progress.add(user_id, goal.id, "quiz_created", "generated", {"questions": questions, "focus": focus})
        return goal, event

    async def evaluate_quiz(self, user_id: ObjectId, ref: str, answers_text: str) -> s.QuizResultOut:
        goal, quiz = await self._resolve_quiz(user_id, ref)
        questions = quiz.data["questions"]
        answers = self._parse_answers(answers_text, len(questions))
        results, score = [], 0
        for number, question in enumerate(questions, start=1):
            correct = question["answer_index"]
            ok = answers[number] == correct
            score += ok
            results.append(s.QuestionResult(number=number, correct=ok, your_answer=LETTERS[answers[number]],
                                            correct_answer=f"{LETTERS[correct]}. {question['options'][correct]}"))
        await self._progress.add(user_id, goal.id, "quiz_attempt", "user", {
            "quiz_id": str(quiz.id), "score": score, "total": len(questions), "answers": {str(k): v for k, v in answers.items()}})
        return s.QuizResultOut(quiz_id=str(quiz.id), topic=goal.topic, score=score, total=len(questions),
                               percent=int(score * 100 / len(questions)), results=results)

    # ------------------------------------------------------------------ internals
    async def _resolve_quiz(self, user_id: ObjectId, ref: str) -> tuple[LearningGoal, LearningEvent]:
        if is_object_id(ref):
            quiz = await self._progress.get(user_id, ObjectId(ref.strip()), "quiz_created")
            goal = await self._goals.get(user_id, quiz.goal_id) if quiz else None
            if quiz and goal:
                return goal, quiz
            raise RecordNotFoundError("I couldn't find that quiz.")
        goal = await self.resolve_goal(user_id, ref)
        quiz = await self._progress.latest(user_id, goal.id, "quiz_created")
        if quiz is None:
            raise RecordNotFoundError(f"There is no quiz for '{goal.topic}' yet. Ask me to create one first.")
        return goal, quiz

    @staticmethod
    def _parse_answers(text: str, total: int) -> dict[int, int]:
        """'B,C,A' (in order) or '1:B 2:C' / '1-B' / '1B'. Every question must be answered with A-D."""
        numbered = re.findall(r"(\d+)\s*[:.\-)]?\s*([A-Da-d])\b", text)
        if numbered:
            parsed = {int(n): LETTERS.index(l.upper()) for n, l in numbered}
        else:
            letters = re.findall(r"\b([A-Da-d])\b", text)
            parsed = {n: LETTERS.index(l.upper()) for n, l in enumerate(letters, start=1)}
        missing = [n for n in range(1, total + 1) if n not in parsed]
        if missing or any(n < 1 or n > total for n in parsed):
            raise ToolValidationError(f"Please answer all {total} questions with A, B, C or D"
                                      + (f" (missing: {', '.join(map(str, missing))})." if missing else "."))
        return parsed

    async def _total_hours(self, user_id: ObjectId, goal_id: ObjectId) -> float:
        return round(sum(e.data.get("hours", 0) for e in await self._progress.events(user_id, goal_id, "hours_logged")), 2)

    async def _lesson_out(self, user_id: ObjectId, goal: LearningGoal, title: str, milestone_id: str | None, custom: bool,
                          *, already: bool) -> s.LessonOut:
        percent = None
        if goal.roadmap:
            percent = (await self._goal_progress(user_id, goal)).percent_complete
        return s.LessonOut(goal_id=str(goal.id), topic=goal.topic, lesson=title, milestone_id=milestone_id, custom=custom,
                           already_completed=already, percent_complete=percent)

    async def _goal_progress(self, user_id: ObjectId, goal: LearningGoal) -> s.GoalProgress:
        milestones = (goal.roadmap or {}).get("milestones", [])
        lessons = await self._progress.events(user_id, goal.id, "lesson_completed")
        done_ids = {e.data.get("milestone_id") for e in lessons if e.data.get("milestone_id")}
        attempts = await self._progress.events(user_id, goal.id, "quiz_attempt")
        best = max((int(a.data["score"] * 100 / a.data["total"]) for a in attempts), default=None)
        if not milestones:
            next_step = "Generate a roadmap to get a step-by-step path."
        else:
            upcoming = next((m for m in milestones if m["id"] not in done_ids), None)
            next_step = (f"Next: {upcoming['title']} (about {upcoming['estimated_hours']}h)." if upcoming
                         else "You've completed every milestone. Take a quiz or set a new goal.")
        return s.GoalProgress(
            goal=s.GoalItem.from_model(goal), milestones_total=len(milestones), milestones_completed=len(done_ids & {m["id"] for m in milestones}),
            percent_complete=int(100 * len(done_ids & {m["id"] for m in milestones}) / len(milestones)) if milestones else 0,
            lessons_completed=len(lessons), hours_logged=await self._total_hours(user_id, goal.id), quiz_attempts=len(attempts),
            best_quiz_percent=best, next_step=next_step)

