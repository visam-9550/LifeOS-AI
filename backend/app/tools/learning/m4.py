"""Module 4 chat tools on the existing LEARNING agent. Each is small and single-purpose; the heavy logic lives in the services.

Planner inputs are flat text (the planner drafts name/value strings), so these tools take simple fields and the services do the work.
Anything generated says so, and nothing here claims code was run or predicts hiring outcomes.
"""
from app.schemas import learning_assessment as a
from app.schemas import learning_career as k
from app.schemas import learning_coding as c
from app.schemas import learning_roadmap as r
from app.schemas.execution import PermissionCategory as Cat
from app.schemas.intent import Intent
from app.schemas.learning import ProgressQueryIn
from app.services.learning.adaptive_service import RecommendationOut
from app.services.learning.assessment_service import AssessmentService, parse_numbered_answers
from app.services.learning.suite import LearningSuite
from app.tools.registry import ToolContext, ToolRegistry, ToolSpec
from app.utils.sensitive import sensitive_reason
from app.core.errors import SensitiveDataError

LLM_TIMEOUT = 90.0


def _no_secrets(text: str) -> None:
    reason = sensitive_reason(text)
    if reason:
        raise SensitiveDataError(f"I will not process that: it contains what looks like a {reason}. Remove it and ask again.")


def _questions_text(o: a.AssessmentOut) -> str:
    body = "\n".join(f"  {n}. [{q.type}, {q.topic}] {q.text}" + ("".join(f"\n       {x['key']}. {x['text']}" for x in q.options) if q.options else "")
                     for n, q in enumerate(o.questions, start=1))
    return (f"Skill assessment for {o.skill} ({o.level}), AI-generated. Answer with numbers, e.g. \"1: B; 2: your explanation\". "
            f"Code answers are read, not run.\n{body}")


def _results_text(o: a.ResultsOut) -> str:
    missed = [f"  {i.question_id[1:]}. {i.explanation}" for i in o.results if i.score < 1]
    return (f"Assessment result for {o.skill}: {o.score_percent}% over {o.answered} answered question(s). {o.proficiency.message}"
            + ("\nTo review:\n" + "\n".join(missed) if missed else "")
            + (f"\nWeak topics: {', '.join(g.topic for g in o.gaps)}." if o.gaps else ""))


def _roadmap_text(o: r.RoadmapV2Out) -> str:
    modules = [m for p in o.phases for m in p.modules]
    lessons = sum(len(m.lessons) for m in modules)
    gaps = [g.skill for g in o.gap_analysis if g.status == "gap"]
    return (f"Roadmap v{o.version} for '{o.topic}' ({o.level}, AI-generated): {len(o.phases)} phase(s), {len(modules)} module(s), {lessons} lesson(s), "
            f"about {o.schedule.total_hours}h. {o.schedule.note}" + (f" Skill gaps to close: {', '.join(gaps)}." if gaps else "")
            + " Nothing is marked done until you complete it. Open it in the Learning workspace.")


def _alignment_text(o: k.AlignmentOut) -> str:
    missing = [x["requirement"] for x in o.requirements if x["status"] in ("missing", "below_verified", "below_self_reported")]
    return (f"Estimated skill alignment for {o.role}: {o.alignment_percent}% ({o.verified_percent}% backed by assessments). {o.met} of {o.total} requirements met."
            + (f" Still to build: {', '.join(missing)}." if missing else "") + f" {o.disclaimer}")


def register(registry: ToolRegistry, suite: LearningSuite) -> None:
    L = Intent.LEARNING

    async def create_assessment(ctx: ToolContext, i: a.AssessmentToolCreateIn) -> a.AssessmentOut:
        doc = await suite.assessments.create(ctx.user_id, a.AssessmentCreateIn(skill=i.skill, level=i.level, count=i.count))
        return AssessmentService.view(doc)

    async def submit_assessment(ctx: ToolContext, i: a.AssessmentToolSubmitIn) -> a.ResultsOut:
        return await suite.assessments.submit(ctx.user_id, i.assessment, parse_numbered_answers(i.answers))

    async def assessment_results(ctx: ToolContext, i: a.AssessmentRefIn) -> a.ResultsOut:
        return await suite.assessments.results(ctx.user_id, i.assessment)

    async def roadmap(ctx: ToolContext, i: r.RoadmapToolIn) -> r.RoadmapV2Out:
        doc = await suite.roadmaps.generate(ctx.user_id, i.goal, i.level)
        return suite.roadmaps.view(doc, await suite.roadmaps.completed_keys(ctx.user_id, doc["goal_id"]))

    async def recommendation(ctx: ToolContext, i: ProgressQueryIn) -> RecommendationOut:
        return await suite.adaptive.recommend(ctx.user_id, None, i.goal)

    async def review_code(ctx: ToolContext, i: c.CodeToolIn) -> c.CodeReviewOut:
        return await suite.coding.review(ctx.user_id, c.CodeReviewIn(code=i.code, language=i.language, task=i.task))

    async def project(ctx: ToolContext, i: c.ProjectToolIn) -> c.ProjectOut:
        return suite.coding.project_out(await suite.coding.create_project(ctx.user_id, c.ProjectCreateIn(topic=i.topic, level=i.level)))

    async def fit(ctx: ToolContext, i: k.AlignmentToolIn) -> k.AlignmentOut:
        return await suite.career.alignment(ctx.user_id, i.role)

    async def interview(ctx: ToolContext, i: k.InterviewToolIn) -> k.InterviewOut:
        return suite.interviews.view(await suite.interviews.create(ctx.user_id, k.InterviewCreateIn(role=i.role, level=i.level, kind=i.kind, count=i.count)))

    specs = [
        ToolSpec("learning_create_assessment", "CREATE_ASSESSMENT", L, "Create a skill assessment (multiple choice and short answers) for a skill",
                 a.AssessmentToolCreateIn, a.AssessmentOut, create_assessment, Cat.INTERNAL_WRITE, timeout_seconds=LLM_TIMEOUT, render=_questions_text,
                 describe=lambda i: f"Create a {i.count}-question {i.level} assessment for {i.skill}"),
        ToolSpec("learning_submit_assessment", "SUBMIT_ASSESSMENT", L, "Submit the user's numbered answers to their latest (or a named) assessment and score them",
                 a.AssessmentToolSubmitIn, a.ResultsOut, submit_assessment, Cat.INTERNAL_WRITE, timeout_seconds=LLM_TIMEOUT, render=_results_text,
                 describe=lambda i: "Score your assessment answers", screen=lambda i: _no_secrets(i.answers)),
        ToolSpec("learning_assessment_results", "GET_ASSESSMENT_RESULTS", L, "Show the results of a submitted assessment", a.AssessmentRefIn, a.ResultsOut,
                 assessment_results, Cat.READ, idempotency="read_only", render=_results_text),
        ToolSpec("learning_generate_roadmap_v2", "GENERATE_LEARNING_ROADMAP", L,
                 "Generate a detailed, versioned roadmap (phases, modules, lessons, skill gaps, schedule) for a goal, using the user's real profile",
                 r.RoadmapToolIn, r.RoadmapV2Out, roadmap, Cat.INTERNAL_WRITE, timeout_seconds=LLM_TIMEOUT, render=_roadmap_text,
                 describe=lambda i: f"Generate a detailed roadmap for the goal matching '{i.goal}'"),
        ToolSpec("learning_recommendation", "GET_LEARNING_RECOMMENDATION", L, "Say what to study next, chosen by fixed rules from the user's results",
                 ProgressQueryIn, RecommendationOut, recommendation, Cat.READ, idempotency="read_only",
                 render=lambda o: f"{o.reason} (rule {o.rule}, {o.confidence} confidence)" + (f" Next lesson: {o.next_lesson['title']}." if o.next_lesson else "")
                 + (f" Exercise: {o.exercise}" if o.exercise else "")),
        ToolSpec("learning_review_code", "REVIEW_CODE", L, "Review code the user pasted: bugs, quality, complexity, suggested tests. The code is NOT run", c.CodeToolIn,
                 c.CodeReviewOut, review_code, Cat.INTERNAL_WRITE, timeout_seconds=LLM_TIMEOUT,
                 render=lambda o: f"{o.summary} Findings: {len(o.findings)}. " + " ".join(f"[{f.severity}] {f.message}" for f in o.findings[:5]) + f" {o.note}",
                 describe=lambda i: "Review your code", screen=lambda i: _no_secrets(i.code)),
        ToolSpec("learning_create_project", "CREATE_PROJECT", L, "Design a practical learning project with milestones for a topic and level", c.ProjectToolIn,
                 c.ProjectOut, project, Cat.INTERNAL_WRITE, timeout_seconds=LLM_TIMEOUT,
                 render=lambda o: f"Project '{o.title}' ({o.level}): {len(o.milestones)} milestones. {o.problem_statement} Open it in the Learning workspace to track it.",
                 describe=lambda i: f"Design a {i.level} project about {i.topic}"),
        ToolSpec("learning_career_fit", "ANALYZE_CAREER_FIT", L, "Estimate how the user's recorded skills align with a target role", k.AlignmentToolIn,
                 k.AlignmentOut, fit, Cat.READ, idempotency="read_only", render=_alignment_text),
        ToolSpec("learning_start_interview", "START_MOCK_INTERVIEW", L, "Prepare a mock interview (questions) for a role", k.InterviewToolIn, k.InterviewOut,
                 interview, Cat.INTERNAL_WRITE, timeout_seconds=LLM_TIMEOUT,
                 render=lambda o: f"Mock {o.kind} interview for {o.role} ({o.level}) is ready with {len(o.questions)} questions. First: {o.questions[0]['text']} "
                 "Answer in the Learning workspace's interview page to get scored feedback.",
                 describe=lambda i: f"Prepare a {i.kind} mock interview for {i.role}"),
    ]
    for spec in specs:
        registry.register(spec)
