"""Module 4: the new chat actions on the LEARNING agent (planner > permission > execution), end to end."""
import pytest

from app.schemas.intent import Intent
from app.schemas.learning_assessment import AssessmentDraft, QuestionDraft
from app.schemas.learning_career import InterviewDraft, InterviewQuestionDraft
from app.schemas.learning_coding import CodeReviewDraft, DimensionDraft, FindingDraft, MilestoneDraft, ProjectDraft
from app.schemas.learning_roadmap import RoadmapPlanDraft
from tests.api.test_learning import L, goal, run
from tests.api.test_learning_mentor import interview_draft, project_draft, review_draft
from tests.api.test_learning_roadmap import plan
from tests.fakes.fake_tools import step


def mcqs(n=3):
    return AssessmentDraft(questions=[QuestionDraft(type="mcq", topic=f"t{i}", text=f"Q{i}?", options=list("abcd"), answer_index=1, explanation=f"E{i}")
                                      for i in range(1, n + 1)])


def test_every_module_4_action_is_registered_and_the_agent_is_executable(app):
    c = app.state.container
    actions = {s.action for s in c.tools.actions_for(Intent.LEARNING)}
    expected = {"CREATE_ASSESSMENT", "SUBMIT_ASSESSMENT", "GET_ASSESSMENT_RESULTS", "GENERATE_LEARNING_ROADMAP", "GET_LEARNING_RECOMMENDATION", "REVIEW_CODE",
                "CREATE_PROJECT", "ANALYZE_CAREER_FIT", "START_MOCK_INTERVIEW", "GET_LEARNING_PROFILE", "UPDATE_LEARNING_PROFILE", "UPDATE_LEARNING_GOAL"}
    assert expected <= actions or expected <= {getattr(s, "action", s) for s in actions}
    assert c.agents.is_executable(Intent.LEARNING)


async def test_assessment_by_chat_create_answer_and_results(authed, llm):
    llm.generated[AssessmentDraft] = mcqs()
    made = await run(authed, llm, "Quiz me on Python", step("s1", "LEARNING", "CREATE_ASSESSMENT", skill="Python", level="beginner", count="3"))
    assert made["execution"]["status"] == "COMPLETED" and "Q1?" in made["response"] and "AI-generated" in made["response"]
    done = await run(authed, llm, "My answers are B, B, A", step("s1", "LEARNING", "SUBMIT_ASSESSMENT", answers="1: B; 2: B; 3: A"))
    assert done["execution"]["status"] == "COMPLETED" and "66.7%" in done["response"] and "Not enough evidence" in done["response"]
    shown = await run(authed, llm, "How did I do?", step("s1", "LEARNING", "GET_ASSESSMENT_RESULTS"), action=False)
    assert "Assessment result for Python" in shown["response"]


async def test_secrets_in_an_answer_are_refused_before_anything_is_stored(authed, llm, app):
    llm.generated[AssessmentDraft] = mcqs()
    await run(authed, llm, "Quiz me", step("s1", "LEARNING", "CREATE_ASSESSMENT", skill="Python", count="3"))
    body = await run(authed, llm, "answers", step("s1", "LEARNING", "SUBMIT_ASSESSMENT", answers="1: my password is hunter2 and card 4111 1111 1111 1111"))
    assert body["execution"]["status"] != "COMPLETED"
    assert await app.state.container.db.skill_assessment_results.count_documents({}) == 0


async def test_the_roadmap_recommendation_and_career_fit_by_chat(authed, llm):
    await goal(authed, llm, "Python")
    llm.generated[RoadmapPlanDraft] = plan()
    built = await run(authed, llm, "Build me a detailed roadmap", step("s1", "LEARNING", "GENERATE_LEARNING_ROADMAP", goal="Python"))
    assert built["execution"]["status"] == "COMPLETED" and "Roadmap v1" in built["response"] and "AI-generated" in built["response"]
    nxt = await run(authed, llm, "What should I study next?", step("s1", "LEARNING", "GET_LEARNING_RECOMMENDATION"), action=False)
    assert "rule R1" in nxt["response"] and "Lesson 1.1" in nxt["response"]
    fit = await run(authed, llm, "How close am I to a backend role?", step("s1", "LEARNING", "ANALYZE_CAREER_FIT", role="Backend Developer"), action=False)
    assert "Estimated skill alignment for Backend Developer" in fit["response"] and "not an employer" in fit["response"].lower()
    unknown = await run(authed, llm, "fit for wizard", step("s1", "LEARNING", "ANALYZE_CAREER_FIT", role="Wizard"), action=False)
    assert unknown["execution"]["status"] != "COMPLETED"


async def test_code_review_by_chat_never_claims_execution_and_refuses_secrets(authed, llm, app):
    llm.generated[CodeReviewDraft] = review_draft()
    ok = await run(authed, llm, "Review my code", step("s1", "LEARNING", "REVIEW_CODE", code="def add(a, b):\n    return a + b", language="python"))
    assert ok["execution"]["status"] == "COMPLETED" and "NOT run" in ok["response"]
    bad = await run(authed, llm, "Review this", step("s1", "LEARNING", "REVIEW_CODE", code='KEY = "sk-abcdefghijklmnopqrstuvwxyz123456"'))
    assert bad["execution"]["status"] != "COMPLETED"
    assert await app.state.container.db.coding_submissions.count_documents({}) == 1  # only the clean one was stored


async def test_project_and_mock_interview_by_chat(authed, llm):
    llm.generated[ProjectDraft] = project_draft()
    proj = await run(authed, llm, "Give me a project", step("s1", "LEARNING", "CREATE_PROJECT", topic="REST APIs", level="intermediate"))
    assert proj["execution"]["status"] == "COMPLETED" and "Todo API" in proj["response"]
    llm.generated[InterviewDraft] = interview_draft(4)
    iv = await run(authed, llm, "Mock interview me", step("s1", "LEARNING", "START_MOCK_INTERVIEW", role="Backend Developer", level="intermediate", count="4"))
    assert iv["execution"]["status"] == "COMPLETED" and "Question 1?" in iv["response"] and "Learning workspace" in iv["response"]
