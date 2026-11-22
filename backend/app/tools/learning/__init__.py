"""Learning tools. Output keeps AI-generated content (roadmaps, quizzes) visibly separate from what the user completed."""
from app.models.learning import LearningEvent, LearningGoal
from app.schemas import learning as s
from app.schemas.execution import PermissionCategory as Cat
from app.schemas.intent import Intent
from app.schemas import learning_profile as lp
from app.services.learning.profile_service import ProfileService
from app.services.learning_service import LETTERS, LearningService
from app.tools.registry import ToolContext, ToolRegistry, ToolSpec

LLM_TOOL_TIMEOUT = 90.0  # roadmap/quiz generation waits on the LLM (which has its own timeout)


def roadmap_out(goal: LearningGoal) -> s.RoadmapOut:
    r = goal.roadmap or {}
    items = [s.MilestoneItem(**m) for m in r.get("milestones", [])]
    return s.RoadmapOut(goal_id=str(goal.id), topic=goal.topic, generated_at=r["generated_at"], milestones=items,
                        total_hours=sum(m.estimated_hours for m in items))


def plan_out(goal: LearningGoal) -> s.StudyPlanOut:
    p = goal.study_plan or {}
    weeks = [s.WeekPlan(week=w["week"], hours=w["hours"], items=[s.WeekItem(**i) for i in w["items"]]) for w in p.get("weeks", [])]
    return s.StudyPlanOut(goal_id=str(goal.id), topic=goal.topic, hours_per_week=p["hours_per_week"], total_weeks=p["total_weeks"],
                          weeks=weeks)


def quiz_out(goal: LearningGoal, quiz: LearningEvent) -> s.QuizOut:
    questions = [s.QuizQuestion(number=n, text=q["text"], options=[s.QuizOption(key=LETTERS[i], text=t) for i, t in enumerate(q["options"])])
                 for n, q in enumerate(quiz.data["questions"], start=1)]  # the answer key is never included here
    return s.QuizOut(quiz_id=str(quiz.id), goal_id=str(goal.id), topic=goal.topic, questions=questions)


def _progress_text(p: s.GoalProgress) -> str:
    quiz = f", best quiz {p.best_quiz_percent}%" if p.best_quiz_percent is not None else ""
    steps = f"{p.milestones_completed}/{p.milestones_total} milestones ({p.percent_complete}%), " if p.milestones_total else ""
    return f"{p.goal.topic}: {steps}{p.lessons_completed} lesson(s) done, {p.hours_logged:g}h logged{quiz}. {p.next_step}"


def register(registry: ToolRegistry, svc: LearningService, profiles: ProfileService | None = None) -> None:
    L = Intent.LEARNING

    async def create_goal(ctx: ToolContext, i: s.GoalCreateIn) -> s.GoalItem:
        return s.GoalItem.from_model(await svc.create_goal(ctx.user_id, i))

    async def roadmap(ctx: ToolContext, i: s.RoadmapIn) -> s.RoadmapOut:
        return roadmap_out(await svc.generate_roadmap(ctx.user_id, i.goal, i.replace))

    async def study_plan(ctx: ToolContext, i: s.StudyPlanIn) -> s.StudyPlanOut:
        return plan_out(await svc.create_study_plan(ctx.user_id, i.goal, i.hours_per_week))

    async def log_hours(ctx: ToolContext, i: s.ProgressLogIn) -> s.HoursOut:
        goal, total = await svc.log_hours(ctx.user_id, i.goal, i.hours)
        return s.HoursOut(goal_id=str(goal.id), topic=goal.topic, hours_added=i.hours, total_hours=total)

    async def complete(ctx: ToolContext, i: s.CompleteLessonIn) -> s.LessonOut:
        return (await svc.complete_lesson(ctx.user_id, i.goal, i.lesson))[1]

    async def progress(ctx: ToolContext, i: s.ProgressQueryIn) -> s.ProgressOut:
        return s.ProgressOut(items=await svc.progress(ctx.user_id, i.goal))

    async def quiz(ctx: ToolContext, i: s.QuizCreateIn) -> s.QuizOut:
        goal, event = await svc.create_quiz(ctx.user_id, i.goal, i.count, i.focus)
        return quiz_out(goal, event)

    async def evaluate(ctx: ToolContext, i: s.QuizEvaluateIn) -> s.QuizResultOut:
        return await svc.evaluate_quiz(ctx.user_id, i.quiz, i.answers)

    async def list_goals(ctx: ToolContext, i: s.ProgressQueryIn) -> s.GoalListOut:
        return s.GoalListOut(items=[s.GoalItem.from_model(g) for g in await svc.list_goals(ctx.user_id)])

    def roadmap_text(o: s.RoadmapOut) -> str:
        lines = [f"  {m.id}. {m.title} (~{m.estimated_hours}h): {m.description}" for m in o.milestones]
        return (f"Here is a suggested roadmap for '{o.topic}' (AI-generated, about {o.total_hours}h in total; "
                "none of it is marked as done):\n" + "\n".join(lines))

    def plan_text(o: s.StudyPlanOut) -> str:
        weeks = [f"  Week {w.week} ({w.hours}h): " + "; ".join(f"{i.milestone} ({i.hours}h)" for i in w.items) for w in o.weeks]
        return f"Study plan for '{o.topic}': {o.total_weeks} week(s) at {o.hours_per_week}h/week, derived from your roadmap:\n" + "\n".join(weeks)

    def quiz_text(o: s.QuizOut) -> str:
        body = "\n".join(f"  {q.number}. {q.text}\n" + "\n".join(f"      {x.key}. {x.text}" for x in q.options) for q in o.questions)
        return (f"Quiz for '{o.topic}' (AI-generated). Reply with your answers, e.g. \"B,C,A,D,B\":\n" + body)

    def result_text(o: s.QuizResultOut) -> str:
        wrong = [f"  {r.number}. you said {r.your_answer}; correct: {r.correct_answer}" for r in o.results if not r.correct]
        return f"Quiz result: {o.score}/{o.total} ({o.percent}%)." + ("\nMissed:\n" + "\n".join(wrong) if wrong else " Perfect score!")

    def lesson_text(o: s.LessonOut) -> str:
        if o.already_completed:
            return f"'{o.lesson}' was already marked complete."
        suffix = f" You're {o.percent_complete}% through the roadmap." if o.percent_complete is not None else ""
        extra = " (recorded as your own lesson, not a roadmap milestone)" if o.custom else ""
        return f"Marked '{o.lesson}' as completed{extra}.{suffix}"

    specs = [
        ToolSpec("learning_create_goal", "CREATE_LEARNING_GOAL", L, "Save a learning goal", s.GoalCreateIn, s.GoalItem, create_goal,
                 Cat.INTERNAL_WRITE, render=lambda o: f"Saved learning goal '{o.topic}'" + (f" ({o.level})." if o.level else "."),
                 describe=lambda i: f"Create learning goal '{i.topic}'"),
        ToolSpec("learning_generate_roadmap", "GENERATE_ROADMAP", L, "Generate and save an AI roadmap for an existing goal",
                 s.RoadmapIn, s.RoadmapOut, roadmap, Cat.INTERNAL_WRITE, timeout_seconds=LLM_TOOL_TIMEOUT, render=roadmap_text,
                 describe=lambda i: f"Generate a roadmap for the goal matching '{i.goal}'"),
        ToolSpec("learning_create_study_plan", "CREATE_STUDY_PLAN", L, "Spread the roadmap over weeks", s.StudyPlanIn,
                 s.StudyPlanOut, study_plan, Cat.INTERNAL_WRITE, render=plan_text,
                 describe=lambda i: f"Create a study plan for the goal matching '{i.goal}'"),
        ToolSpec("learning_log_hours", "UPDATE_LEARNING_PROGRESS", L, "Log study hours the user reports", s.ProgressLogIn, s.HoursOut,
                 log_hours, Cat.INTERNAL_WRITE,
                 render=lambda o: f"Logged {o.hours_added:g}h for '{o.topic}' ({o.total_hours:g}h in total).",
                 describe=lambda i: f"Log {i.hours:g}h for the goal matching '{i.goal}'"),
        ToolSpec("learning_complete_lesson", "COMPLETE_LESSON", L, "Record a lesson or milestone the user completed", s.CompleteLessonIn,
                 s.LessonOut, complete, Cat.INTERNAL_WRITE, render=lesson_text,
                 describe=lambda i: f"Mark '{i.lesson}' complete for the goal matching '{i.goal}'"),
        ToolSpec("learning_progress", "GET_LEARNING_PROGRESS", L, "Show learning progress and the next step", s.ProgressQueryIn,
                 s.ProgressOut, progress, Cat.READ, idempotency="read_only",
                 render=lambda o: "You have no active learning goals." if not o.items else "\n".join(_progress_text(p) for p in o.items)),
        ToolSpec("learning_create_quiz", "CREATE_QUIZ", L, "Generate and save an AI quiz for a goal", s.QuizCreateIn, s.QuizOut, quiz,
                 Cat.INTERNAL_WRITE, timeout_seconds=LLM_TOOL_TIMEOUT, render=quiz_text,
                 describe=lambda i: f"Create a {i.count}-question quiz for the goal matching '{i.goal}'"),
        ToolSpec("learning_evaluate_quiz", "EVALUATE_QUIZ", L, "Grade the user's quiz answers", s.QuizEvaluateIn, s.QuizResultOut,
                 evaluate, Cat.INTERNAL_WRITE, render=result_text, describe=lambda i: "Grade your quiz answers"),
        ToolSpec("learning_list_goals", "LIST_LEARNING_GOALS", L, "List active learning goals", s.ProgressQueryIn, s.GoalListOut,
                 list_goals, Cat.READ, idempotency="read_only",
                 render=lambda o: "You have no active learning goals." if not o.items else "Your learning goals:\n" + "\n".join(
                     f"  - {g.topic}" + (" (roadmap ready)" if g.has_roadmap else "") for g in o.items)),
    ]
    async def update_goal(ctx: ToolContext, i: s.GoalPatchIn) -> s.GoalItem:
        return s.GoalItem.from_model(await svc.update_goal(ctx.user_id, i))

    specs.append(ToolSpec("learning_update_goal", "UPDATE_LEARNING_GOAL", L, "Change a learning goal (topic, level, date, hours, target role, skills, priority, status)",
                          s.GoalPatchIn, s.GoalItem, update_goal, Cat.INTERNAL_WRITE,
                          render=lambda o: f"Updated learning goal '{o.topic}'.", describe=lambda i: f"Update the goal matching '{i.goal}'"))

    if profiles is not None:
        specs.extend(_profile_specs(profiles))
    for spec in specs:
        registry.register(spec)


def _profile_text(o: lp.ProfileOut) -> str:
    skills = ", ".join(f"{k.name} ({k.verified_level + ', verified' if k.verified else (k.self_reported_level or 'level not stated') + ', self-reported'})"
                       for k in o.skills) or "none yet"
    return (f"Your learning profile: experience {o.experience_level or 'not stated'}; target roles: {', '.join(o.target_roles) or 'none'}; "
            f"skills: {skills}; {len(o.courses)} course(s), {len(o.projects)} project(s) recorded. {o.note}")


def _profile_specs(profiles: ProfileService) -> list[ToolSpec]:
    L = Intent.LEARNING

    async def get_profile(ctx: ToolContext, i: s.ProgressQueryIn) -> lp.ProfileOut:
        return lp.ProfileOut.from_model(await profiles.get(ctx.user_id))

    async def update_profile(ctx: ToolContext, i: lp.ProfileToolIn) -> lp.ProfileOut:
        profile, _ = await profiles.upsert(ctx.user_id, i.to_patch())
        return lp.ProfileOut.from_model(profile)

    return [
        ToolSpec("learning_get_profile", "GET_LEARNING_PROFILE", L, "Show the user's learning profile (skills, roles, experience)", s.ProgressQueryIn,
                 lp.ProfileOut, get_profile, Cat.READ, idempotency="read_only", render=_profile_text),
        ToolSpec("learning_update_profile", "UPDATE_LEARNING_PROFILE", L,
                 "Add or correct what the user states about themselves: skills and their own level, target roles, experience, courses, projects. Never guess or add anything the user did not say",
                 lp.ProfileToolIn, lp.ProfileOut, update_profile, Cat.INTERNAL_WRITE,
                 render=lambda o: "Saved to your learning profile (levels you give are recorded as self-reported).",
                 describe=lambda i: "Update your learning profile"),
    ]
