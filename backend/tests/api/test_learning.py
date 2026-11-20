"""Learning agent (real tools, real persistence, scripted LLM content) through chat and REST."""
import pytest

from app.core.errors import LLMProviderError
from app.schemas.intent import Intent
from app.schemas.learning import MilestoneDraft, QuestionDraft, QuizDraft, RoadmapDraft
from tests.api.test_assistant import chat
from tests.api.test_execution import plan_for
from tests.conftest import register
from tests.fakes.fake_llm import make_intent
from tests.fakes.fake_tools import step

L = Intent.LEARNING


def roadmap(*hours: int) -> RoadmapDraft:
    titles = ["Python basics", "Functions and modules", "Data structures", "Basics of testing", "Web projects", "Deployment"]
    return RoadmapDraft(milestones=[MilestoneDraft(title=titles[n], description=f"Learn {titles[n].lower()}", estimated_hours=h)
                                    for n, h in enumerate(hours)])


def quiz(n: int = 3, correct=(1, 2, 0)) -> QuizDraft:
    return QuizDraft(questions=[QuestionDraft(text=f"Question {i + 1}?", options=[f"opt{i}a", f"opt{i}b", f"opt{i}c", f"opt{i}d"],
                                              answer_index=correct[i % len(correct)]) for i in range(n)])


async def run(authed, llm, text, *steps, action=True, intents=(L,)):
    plan_for(llm, list(intents), *steps, action=action)
    r = await chat(authed, text)
    assert r.status_code == 200, r.text
    return r.json()


async def goal(authed, llm, topic="Python", **extra):
    body = await run(authed, llm, f"I want to learn {topic}", step("s1", "LEARNING", "CREATE_LEARNING_GOAL", topic=topic, **extra))
    assert body["execution"]["status"] == "COMPLETED", body
    return body


async def with_roadmap(authed, llm, hours=(4, 6, 3), topic="Python"):
    await goal(authed, llm, topic)
    llm.generated[RoadmapDraft] = roadmap(*hours)
    body = await run(authed, llm, "Make a roadmap", step("s1", "LEARNING", "GENERATE_ROADMAP", goal=topic))
    assert body["execution"]["status"] == "COMPLETED", body
    return body


# ---------------------------------------------------------------- goals (+ brief scenario 8, partially available)
async def test_create_goal_normalizes_and_persists(authed, llm, db):
    body = await goal(authed, llm, "  Learn   Rust ", level="Beginner", hours_per_week="6", target_date="2027-03-01")
    assert "Saved learning goal 'Learn Rust' (beginner)" in body["response"]
    doc = await db.learning_goals.find_one({})
    assert (doc["topic"], doc["level"], doc["hours_per_week"], doc["target_date"], doc["status"]) == ("Learn Rust", "beginner", 6, "2027-03-01", "active")
    assert doc["roadmap"] is None and doc["study_plan"] is None


async def test_goal_from_a_course_search_reports_that_research_is_not_available_yet(authed, llm, db):
    # "Find a Python course and create a learning goal from it": RESEARCH has no provider yet, so only the goal part is done.
    body = await run(authed, llm, "Find a Python course and create a learning goal from it",
                     step("s1", "LEARNING", "CREATE_LEARNING_GOAL", topic="Python"), intents=(Intent.RESEARCH, L))
    assert body["execution"]["status"] == "COMPLETED" and await db.learning_goals.count_documents({}) == 1
    assert "Not available yet, so not done: Research Agent." in body["response"]  # never pretends a course was found
    assert "course" not in (await db.learning_goals.find_one({}))["topic"].lower()


# ---------------------------------------------------------------- roadmap (generated content)
async def test_roadmap_is_stored_as_generated_and_is_not_progress(authed, llm, db):
    body = await with_roadmap(authed, llm)
    assert "AI-generated" in body["response"] and "none of it is marked as done" in body["response"]
    doc = await db.learning_goals.find_one({})
    assert doc["roadmap"]["origin"] == "generated" and [m["id"] for m in doc["roadmap"]["milestones"]] == ["m1", "m2", "m3"]
    progress = (await authed.get("/api/v1/learning/progress")).json()["items"][0]
    assert (progress["milestones_total"], progress["milestones_completed"], progress["percent_complete"], progress["lessons_completed"]) == (3, 0, 0, 0)
    assert progress["next_step"].startswith("Next: Python basics")


async def test_goal_and_roadmap_can_be_chained_in_one_request(authed, llm):
    llm.generated[RoadmapDraft] = roadmap(5, 5, 5)
    body = await run(authed, llm, "Set a Python goal and plan it out",
                     step("a", "LEARNING", "CREATE_LEARNING_GOAL", topic="Python"),
                     step("b", "LEARNING", "GENERATE_ROADMAP", ["a"], goal="Python"))
    assert [s["status"] for s in body["execution"]["steps"]] == ["SUCCEEDED", "SUCCEEDED"]


async def test_roadmap_needs_an_existing_goal(authed, llm, db):
    llm.generated[RoadmapDraft] = roadmap(1, 1, 1)
    body = await run(authed, llm, "Roadmap for Go", step("s1", "LEARNING", "GENERATE_ROADMAP", goal="Go"))
    assert body["execution"]["steps"][0]["error_code"] == "record_not_found"


async def test_existing_roadmap_is_not_overwritten_unless_asked_and_safe(authed, llm, db):
    await with_roadmap(authed, llm)
    again = await run(authed, llm, "Another roadmap", step("s1", "LEARNING", "GENERATE_ROADMAP", goal="Python"))
    assert again["execution"]["steps"][0]["error_code"] == "tool_validation_failed" and "already has a roadmap" in again["response"]
    llm.generated[RoadmapDraft] = roadmap(2, 2, 2, 2)
    replaced = await run(authed, llm, "Replace it", step("s1", "LEARNING", "GENERATE_ROADMAP", goal="Python", replace="true"))
    assert replaced["execution"]["status"] == "COMPLETED" and len((await db.learning_goals.find_one({}))["roadmap"]["milestones"]) == 4
    await run(authed, llm, "Done basics", step("s1", "LEARNING", "COMPLETE_LESSON", goal="Python", lesson="m1"))
    blocked = await run(authed, llm, "Replace again", step("s1", "LEARNING", "GENERATE_ROADMAP", goal="Python", replace="true"))
    assert "can't be replaced" in blocked["response"]


async def test_llm_failure_stores_nothing_and_reports_a_typed_error(authed, llm, db):
    await goal(authed, llm)
    llm.generated[RoadmapDraft] = LLMProviderError()
    body = await run(authed, llm, "Roadmap", step("s1", "LEARNING", "GENERATE_ROADMAP", goal="Python"))
    assert body["execution"]["steps"][0]["error_code"] == "llm_provider_error"
    assert (await db.learning_goals.find_one({}))["roadmap"] is None


# ---------------------------------------------------------------- study plan (derived)
async def test_study_plan_fills_each_week_up_to_the_hour_budget(authed, llm, db):
    await with_roadmap(authed, llm, hours=(4, 6, 3))
    body = await run(authed, llm, "Plan my weeks", step("s1", "LEARNING", "CREATE_STUDY_PLAN", goal="Python", hours_per_week="5"))
    plan = (await db.learning_goals.find_one({}))["study_plan"]
    assert plan["origin"] == "derived" and plan["total_weeks"] == 3
    assert [[(i["milestone"], i["hours"]) for i in w["items"]] for w in plan["weeks"]] == [
        [("Python basics", 4), ("Functions and modules", 1)], [("Functions and modules", 5)], [("Data structures", 3)]]
    assert "3 week(s) at 5h/week" in body["response"]


async def test_study_plan_requires_a_roadmap_first(authed, llm):
    await goal(authed, llm)
    body = await run(authed, llm, "Plan", step("s1", "LEARNING", "CREATE_STUDY_PLAN", goal="Python"))
    assert "Generate a roadmap first" in body["response"]


# ---------------------------------------------------------------- user progress
async def test_hours_and_lessons_accumulate_into_progress(authed, llm):
    await with_roadmap(authed, llm, hours=(4, 6, 3))
    await run(authed, llm, "2h today", step("s1", "LEARNING", "UPDATE_LEARNING_PROGRESS", goal="python", hours="2"))
    logged = await run(authed, llm, "1.5h more", step("s1", "LEARNING", "UPDATE_LEARNING_PROGRESS", goal="python", hours="1.5"))
    assert "3.5h in total" in logged["response"]
    done = await run(authed, llm, "Finished functions", step("s1", "LEARNING", "COMPLETE_LESSON", goal="Python", lesson="functions"))
    assert "Marked 'Functions and modules' as completed" in done["response"] and "33% through the roadmap" in done["response"]
    status = await run(authed, llm, "How am I doing?", step("s1", "LEARNING", "GET_LEARNING_PROGRESS"), action=False)
    assert "1/3 milestones (33%)" in status["response"] and "3.5h logged" in status["response"]
    assert "Next: Python basics" in status["response"]


@pytest.mark.parametrize("hours", ["0", "-1", "25", "many"])
async def test_invalid_hours_are_rejected(authed, llm, hours):
    await goal(authed, llm)
    body = await run(authed, llm, "log", step("s1", "LEARNING", "UPDATE_LEARNING_PROGRESS", goal="Python", hours=hours))
    assert body["execution"]["error_code"] == "tool_validation_failed"


async def test_completing_a_lesson_is_idempotent_and_supports_ids_and_custom_lessons(authed, llm, db):
    await with_roadmap(authed, llm)
    first = await run(authed, llm, "done", step("s1", "LEARNING", "COMPLETE_LESSON", goal="Python", lesson="m1"))
    again = await run(authed, llm, "done again", step("s1", "LEARNING", "COMPLETE_LESSON", goal="Python", lesson="python basics"))
    assert "Marked 'Python basics' as completed" in first["response"] and "already marked complete" in again["response"]
    assert await db.learning_progress.count_documents({"kind": "lesson_completed"}) == 1
    custom = await run(authed, llm, "read a book", step("s1", "LEARNING", "COMPLETE_LESSON", goal="Python", lesson="Read Fluent Python ch. 3"))
    assert "recorded as your own lesson, not a roadmap milestone" in custom["response"]
    progress = (await authed.get("/api/v1/learning/progress")).json()["items"][0]
    assert progress["milestones_completed"] == 1 and progress["lessons_completed"] == 2  # custom lesson doesn't inflate roadmap %


async def test_ambiguous_milestone_words_are_not_guessed(authed, llm, db):
    await with_roadmap(authed, llm, hours=(2, 2, 2, 2))  # "Python basics" and "Basics of testing" both contain "basics"
    body = await run(authed, llm, "done basics", step("s1", "LEARNING", "COMPLETE_LESSON", goal="Python", lesson="basics"))
    assert body["execution"]["steps"][0]["error_code"] == "ambiguous_reference"
    assert await db.learning_progress.count_documents({"kind": "lesson_completed"}) == 0


async def test_progress_with_no_goals_is_honest(authed, llm):
    body = await run(authed, llm, "progress?", step("s1", "LEARNING", "GET_LEARNING_PROGRESS"), action=False)
    assert "no active learning goals" in body["response"]


async def test_finishing_every_milestone_changes_the_next_step(authed, llm):
    await with_roadmap(authed, llm, hours=(1, 1, 1))
    for m in ("m1", "m2", "m3"):
        await run(authed, llm, "done", step("s1", "LEARNING", "COMPLETE_LESSON", goal="Python", lesson=m))
    assert "completed every milestone" in (await authed.get("/api/v1/learning/progress")).json()["items"][0]["next_step"]


# ---------------------------------------------------------------- quizzes
async def test_quiz_never_reveals_the_answer_key_and_is_generated_content(authed, llm, db):
    await with_roadmap(authed, llm)
    llm.generated[QuizDraft] = quiz(3)
    body = await run(authed, llm, "Quiz me", step("s1", "LEARNING", "CREATE_QUIZ", goal="Python", count="3"))
    text = body["response"] + str(body["execution"])
    assert "AI-generated" in body["response"] and "Question 2?" in body["response"] and "answer_index" not in text
    event = await db.learning_progress.find_one({"kind": "quiz_created"})
    assert event["origin"] == "generated" and [q["answer_index"] for q in event["data"]["questions"]] == [1, 2, 0]


async def test_quiz_with_the_wrong_question_count_is_rejected(authed, llm, db):
    await goal(authed, llm)
    llm.generated[QuizDraft] = quiz(4)
    body = await run(authed, llm, "Quiz me", step("s1", "LEARNING", "CREATE_QUIZ", goal="Python", count="5"))
    assert body["execution"]["steps"][0]["error_code"] == "tool_validation_failed"
    assert await db.learning_progress.count_documents({"kind": "quiz_created"}) == 0


async def test_quiz_evaluation_is_deterministic_and_recorded_as_user_progress(authed, llm, db):
    await goal(authed, llm)
    llm.generated[QuizDraft] = quiz(3)  # correct answers: B, C, A
    await run(authed, llm, "Quiz me", step("s1", "LEARNING", "CREATE_QUIZ", goal="Python", count="3"))
    graded = await run(authed, llm, "B, C, D", step("s1", "LEARNING", "EVALUATE_QUIZ", quiz="Python", answers="B, C, D"))
    assert "2/3 (66%)" in graded["response"] and "3. you said D; correct: A. opt2a" in graded["response"]
    numbered = await run(authed, llm, "again", step("s1", "LEARNING", "EVALUATE_QUIZ", quiz="Python", answers="1:B 2:C 3:A"))
    assert "3/3 (100%)" in numbered["response"] and "Perfect score" in numbered["response"]
    attempts = await db.learning_progress.find({"kind": "quiz_attempt"}).to_list(length=None)
    assert [a["origin"] for a in attempts] == ["user", "user"] and [a["data"]["score"] for a in attempts] == [2, 3]
    progress = (await authed.get("/api/v1/learning/progress")).json()["items"][0]
    assert progress["quiz_attempts"] == 2 and progress["best_quiz_percent"] == 100


@pytest.mark.parametrize("answers", ["B,C", "1:B 2:C", "Z,Y,X", "all of them"])
async def test_incomplete_or_invalid_answers_are_not_graded(authed, llm, db, answers):
    await goal(authed, llm)
    llm.generated[QuizDraft] = quiz(3)
    await run(authed, llm, "Quiz me", step("s1", "LEARNING", "CREATE_QUIZ", goal="Python", count="3"))
    body = await run(authed, llm, "answers", step("s1", "LEARNING", "EVALUATE_QUIZ", quiz="Python", answers=answers))
    assert body["execution"]["steps"][0]["error_code"] == "tool_validation_failed" and "answer all 3 questions" in body["response"]
    assert await db.learning_progress.count_documents({"kind": "quiz_attempt"}) == 0


async def test_evaluating_without_a_quiz_says_so(authed, llm):
    await goal(authed, llm)
    body = await run(authed, llm, "grade", step("s1", "LEARNING", "EVALUATE_QUIZ", quiz="Python", answers="A,B,C"))
    assert body["execution"]["steps"][0]["error_code"] == "record_not_found" and "create one first" in body["response"]


# ---------------------------------------------------------------- REST + isolation
async def test_rest_goals_roadmap_and_progress(authed, llm):
    created = await authed.post("/api/v1/learning/goals", json={"topic": "Statistics", "level": "INTERMEDIATE"})
    assert created.status_code == 201 and created.json()["level"] == "intermediate"
    llm.generated[RoadmapDraft] = roadmap(3, 3, 3)
    built = await authed.post("/api/v1/learning/roadmaps", json={"goal": "statistics"})
    assert built.status_code == 201 and built.json()["origin"] == "generated" and built.json()["total_hours"] == 9
    assert (await authed.get("/api/v1/learning/goals")).json()["items"][0]["has_roadmap"] is True
    assert (await authed.get("/api/v1/learning/progress?goal=statistics")).json()["items"][0]["milestones_total"] == 3
    assert (await authed.post("/api/v1/learning/goals", json={"topic": "x", "hours_per_week": 0})).status_code == 422
    assert (await authed.post("/api/v1/learning/roadmaps", json={"goal": "nothing like it"})).json()["error"]["code"] == "record_not_found"


async def test_learning_data_is_private_to_each_user(authed, llm, make_client):
    created = (await authed.post("/api/v1/learning/goals", json={"topic": "Secret Topic"})).json()
    mallory = await make_client()
    await register(mallory, "mallory@example.com", "Mallory M")
    assert (await mallory.get("/api/v1/learning/goals")).json()["items"] == []
    assert (await mallory.get("/api/v1/learning/progress")).json()["items"] == []
    llm.generated[RoadmapDraft] = roadmap(1, 1, 1)
    for ref in ("secret topic", created["id"]):
        body = (await mallory.post("/api/v1/learning/roadmaps", json={"goal": ref}))
        assert body.status_code == 404
    plan_for(llm, [L], step("s1", "LEARNING", "COMPLETE_LESSON", goal=created["id"], lesson="x"))
    chat_body = (await chat(mallory, "complete")).json()
    assert chat_body["execution"]["steps"][0]["error_code"] == "record_not_found"
    assert (await authed.get("/api/v1/learning/goals")).json()["items"][0]["has_roadmap"] is False


async def test_learning_endpoints_require_authentication(client):
    assert (await client.get("/api/v1/learning/goals")).status_code == 401
    assert (await client.get("/api/v1/learning/progress")).status_code == 401
