"""Module 4 Phases 7-9: coding mentor, projects, adaptive engine, career mentor, mock interviews."""
import pytest

from app.learning import adaptive
from app.learning import roles as R
from app.schemas.learning_career import (AnswerEvalDraft, DimensionScoreDraft, EvalPointDraft, InterviewDraft, InterviewQuestionDraft, JobDraft,
                                         PointDraft, ResumeDraft)
from app.schemas.learning_coding import (CodeReviewDraft, ComplexityDraft, DimensionDraft, FindingDraft, MilestoneDraft, ProjectDraft,
                                         ProjectReviewDraft, ReviewItemDraft, SuggestedTestDraft)
from app.schemas.learning_roadmap import LessonContentDraft
from tests.api.test_learning_roadmap import build, lesson_content, plan
from tests.conftest import register

L = "/api/v1/learning"
P = f"{L}/profile"

CODE = "def add(a, b):\n    return a + b\n\nprint(add(1, 2))\n"


# ================================================================ coding mentor
def review_draft(**kw) -> CodeReviewDraft:
    base = dict(summary="Simple and clear.",
                scores=[DimensionDraft(category="correctness", score=5, reason="ok"), DimensionDraft(category="Edge Cases", score=9, reason="clamped"),
                        DimensionDraft(category="style", score=3, reason="not a real category")],
                findings=[FindingDraft(category="readability", severity="WARNING", line=2, message="Add a docstring", suggestion="Describe it"),
                          FindingDraft(category="security", severity="error", line=999, message="Bad line number"),
                          FindingDraft(category="vibes", message="unknown category")],
                complexity=ComplexityDraft(time="O(1)", space="O(1)"), suggested_tests=[SuggestedTestDraft(name="basic", input="add(1,2)", expected="3")],
                hints=["Think about types"], refactoring=["Add type hints"])
    base.update(kw)
    return CodeReviewDraft(**base)


async def test_a_review_is_validated_and_never_claims_the_code_ran(authed, llm):
    llm.generated[CodeReviewDraft] = review_draft()
    r = await authed.post(f"{L}/code-review", json={"code": CODE, "language": "python", "task": "add numbers"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["executed"] is False and body["execution"] is None and "NOT run" in body["note"]
    assert {s["category"]: s["score"] for s in body["scores"]} == {"correctness": 5, "edge_cases": 5}  # 9 clamped, the fake category dropped
    assert body["overall"] == 5.0
    assert [(f["category"], f["severity"], f["line"]) for f in body["findings"]] == [("readability", "warning", 2), ("security", "error", None)]
    assert body["suggested_tests"][0]["expected"] == "3" and body["complexity"]["time"] == "O(1)"
    assert (await authed.get(f"{L}/code-review/{body['id']}")).json()["summary"] == "Simple and clear."
    assert (await authed.get(f"{L}/code-review")).json()["items"][0]["executed"] is False


async def test_secrets_in_code_are_refused_and_not_stored(authed, llm, app):
    r = await authed.post(f"{L}/code-review", json={"code": 'API_KEY = "sk-abcdefghijklmnopqrstuvwxyz123456"\nprint(1)'})
    assert r.status_code == 422 and r.json()["error"]["code"] == "sensitive_data_rejected"
    assert await app.state.container.db.coding_submissions.count_documents({}) == 0


async def test_only_a_real_executor_result_is_reported_as_execution(authed, llm, app):
    class Sandbox:
        async def run(self, language, code, tests):
            return {"passed": 1, "failed": 0, "tests": len(tests)}
    app.state.container.learning.coding._executor = Sandbox()
    llm.generated[CodeReviewDraft] = review_draft()
    body = (await authed.post(f"{L}/code-review", json={"code": CODE})).json()
    assert body["executed"] is True and body["execution"] == {"passed": 1, "failed": 0, "tests": 1}
    assert "sandbox ran" in body["note"]


async def test_reviews_are_private(authed, llm, make_client):
    llm.generated[CodeReviewDraft] = review_draft()
    rid = (await authed.post(f"{L}/code-review", json={"code": CODE})).json()["id"]
    bob = await make_client()
    await register(bob, email="bob@example.com", name="Bob Example")
    assert (await bob.get(f"{L}/code-review/{rid}")).status_code == 404
    assert (await bob.get(f"{L}/code-review")).json()["items"] == []


# ================================================================ projects
def project_draft(n: int = 3) -> ProjectDraft:
    return ProjectDraft(title="Todo API", problem_statement="Build a small API.", learning_outcomes=["REST"], prerequisites=["Python basics"],
                        tech_stack=["FastAPI"], requirements=["CRUD endpoints"], architecture="Router > service > storage", testing="pytest", deployment="Docker",
                        evaluation_criteria=["Works"], milestones=[MilestoneDraft(title=f"Step {i}", tasks=[f"Task {i}"], deliverable=f"D{i}") for i in range(1, n + 1)])


async def test_projects_are_complete_validated_and_progress_only_when_the_user_marks_done(authed, llm):
    llm.generated[ProjectDraft] = project_draft()
    r = await authed.post(f"{L}/projects", json={"topic": "REST APIs", "level": "intermediate"})
    assert r.status_code == 201, r.text
    p = r.json()
    assert [m["id"] for m in p["milestones"]] == ["ms1", "ms2", "ms3"] and p["progress_percent"] == 0.0 and p["tech_stack"] == ["FastAPI"]
    assert "not run" in p["note"]
    one = (await authed.patch(f"{L}/projects/{p['id']}/milestones/ms1", json={"status": "done", "notes": "  finished  "})).json()
    assert one["progress_percent"] == 33.3 and one["milestones"][0]["notes"] == "finished" and one["milestones_done"] == 1
    assert (await authed.patch(f"{L}/projects/{p['id']}/milestones/ms2", json={"status": "finished"})).status_code == 422
    assert (await authed.patch(f"{L}/projects/{p['id']}/milestones/ms9", json={"status": "done"})).status_code == 404


async def test_a_thin_project_plan_is_refused(authed, llm):
    llm.generated[ProjectDraft] = project_draft(2)
    assert (await authed.post(f"{L}/projects", json={"topic": "x"})).status_code == 422
    assert (await authed.get(f"{L}/projects")).json()["items"] == []


async def test_milestone_review_keeps_only_quotes_from_the_submission_and_never_changes_status(authed, llm):
    llm.generated[ProjectDraft] = project_draft()
    p = (await authed.post(f"{L}/projects", json={"topic": "REST APIs"})).json()
    llm.generated[ProjectReviewDraft] = ProjectReviewDraft(
        done_well=[ReviewItemDraft(text="Clear routes", quote="@app.get('/todos')"), ReviewItemDraft(text="Great tests", quote="a quote that is not there")],
        missing=[ReviewItemDraft(text="No validation")], bugs=[], next_steps=["Add validation"])
    r = await authed.post(f"{L}/projects/{p['id']}/milestones/ms1/review", json={"submission": "I wrote @app.get('/todos') returning a list.", "code": "def todos(): ..."})
    body = r.json()
    assert r.status_code == 200 and body["executed"] is False
    assert [(x["text"], x["quote_verified"]) for x in body["done_well"]] == [("Clear routes", True), ("Great tests", False)] and body["done_well"][1]["quote"] == ""
    shown = (await authed.get(f"{L}/projects/{p['id']}")).json()
    assert shown["milestones"][0]["status"] == "todo" and shown["milestones"][0]["reviews"] == 1


async def test_projects_are_private(authed, llm, make_client):
    llm.generated[ProjectDraft] = project_draft()
    p = (await authed.post(f"{L}/projects", json={"topic": "REST"})).json()
    bob = await make_client()
    await register(bob, email="bob@example.com", name="Bob Example")
    assert (await bob.get(f"{L}/projects/{p['id']}")).status_code == 404
    assert (await bob.patch(f"{L}/projects/{p['id']}/milestones/ms1", json={"status": "done"})).status_code == 404
    assert (await bob.post(f"{L}/projects/{p['id']}/milestones/ms1/review", json={"submission": "x"})).status_code == 404


# ================================================================ adaptive engine
CFG = dict(advance=0.8, practice=0.6, repeat=0.4)
NEXT = {"id": "r:l2", "title": "Lesson 2", "module": "Module 1"}


def rec(**kw):
    base = dict(last_check_percent=None, last_assessment_percent=None, gaps=[], prerequisite=None, next_lesson=NEXT, exercise="Practise it",
                lessons_done=1, lessons_total=4)
    base.update(kw)
    return adaptive.recommend(adaptive.Signals(**base), **CFG)


@pytest.mark.parametrize("kw,action,rule", [
    (dict(lessons_done=4), "advance", "R0"), (dict(), "advance", "R1"), (dict(last_check_percent=90), "advance", "R2"),
    (dict(last_check_percent=90, gaps=["loops"]), "additional_practice", "R3"), (dict(last_check_percent=80), "advance", "R2"),
    (dict(last_check_percent=70), "assign_exercise", "R4"), (dict(last_check_percent=60), "assign_exercise", "R4"),
    (dict(last_check_percent=50), "repeat_concept", "R5"), (dict(last_check_percent=40), "repeat_concept", "R5"),
    (dict(last_check_percent=30, prerequisite="Basics"), "reassess_prerequisite", "R6"), (dict(last_check_percent=30), "revision_material", "R7"),
    (dict(last_assessment_percent=95), "advance", "R2"), (dict(last_check_percent=30, last_assessment_percent=99), "revision_material", "R7")])
def test_every_rule_branch(kw, action, rule):
    r = rec(**kw)
    assert (r.action, r.rule) == (action, rule)


def test_recommendations_carry_their_evidence_and_the_exercise():
    r = rec(last_check_percent=70)
    assert r.exercise == "Practise it" and r.evidence["score_percent"] == 70 and r.evidence["source"] == "lesson knowledge check"
    assert r.evidence["thresholds_percent"]["advance"] == 80 and "70%" in r.reason
    assert rec().confidence == "low" and rec(last_check_percent=95).confidence == "high"


async def completed(client, llm, rm, lesson_index, answers):
    lessons = [les for m in rm["phases"][0]["modules"] for les in m["lessons"]]
    lid = lessons[lesson_index]["id"]
    llm.generated[LessonContentDraft] = lesson_content()
    await client.get(f"{L}/lessons/{lid}")
    return (await client.post(f"{L}/lessons/{lid}/complete", json={"answers": answers})).json()


async def test_the_recommendation_follows_the_learners_real_results(authed, llm):
    _, rm = await build(authed, llm)
    first = (await authed.get(f"{L}/recommendations")).json()
    assert (first["action"], first["rule"]) == ("advance", "R1") and first["next_lesson"]["title"] == "Lesson 1.1"

    await completed(authed, llm, rm, 0, {"1": "B", "2": "B"})  # 100%
    r = (await authed.get(f"{L}/recommendations", params={"roadmap": rm["id"]})).json()
    assert (r["action"], r["rule"]) == ("advance", "R2") and r["next_lesson"]["title"] == "Lesson 1.2" and r["roadmap_id"] == rm["id"]

    await completed(authed, llm, rm, 1, {"1": "B", "2": "A"})  # 50%
    r = (await authed.get(f"{L}/recommendations")).json()
    assert (r["action"], r["rule"]) == ("repeat_concept", "R5") and r["evidence"]["score_percent"] == 50.0

    await completed(authed, llm, rm, 2, {"1": "A", "2": "A"})  # 0%; the next lesson is in module 2, which builds on module 1
    r = (await authed.get(f"{L}/recommendations")).json()
    assert (r["action"], r["rule"], r["prerequisite"]) == ("reassess_prerequisite", "R6", "Module 1")


async def test_a_finished_roadmap_and_a_missing_roadmap(authed, llm):
    assert (await authed.get(f"{L}/recommendations")).status_code == 404
    _, rm = await build(authed, llm)
    for i in range(4):
        await completed(authed, llm, rm, i, {})
    r = (await authed.get(f"{L}/recommendations")).json()
    assert (r["action"], r["rule"], r["next_lesson"]) == ("advance", "R0", None)


async def test_recommendations_are_private(authed, llm, make_client):
    _, rm = await build(authed, llm)
    bob = await make_client()
    await register(bob, email="bob@example.com", name="Bob Example")
    assert (await bob.get(f"{L}/recommendations", params={"roadmap": rm["id"]})).status_code == 404


# ================================================================ career
async def set_skills(client, db, *skills):
    """skills: (name, self_reported, verified)"""
    await client.post(P, json={"skills": [{"name": n, "level": s} for n, s, _ in skills]})
    doc = await db.learning_profiles.find_one({})
    rows = doc["skills"]
    for row, (_, _, verified) in zip(rows, skills):
        row["verified_level"] = verified
    await db.learning_profiles.update_one({"_id": doc["_id"]}, {"$set": {"skills": rows}})


MINI = {"name": "Mini Role", "requirements": [{"name": "Python", "level": "intermediate", "weight": 5}, {"name": "SQL", "level": "beginner", "weight": 5}]}


def test_alignment_rules_pure():
    reqs = R.all_roles([{"name": "Mini", "requirements": [{"name": "Python", "level": "intermediate", "weight": 5, "aliases": []},
                                                            {"name": "SQL", "level": "beginner", "weight": 5, "aliases": []}]}])["Mini"]
    skills = lambda *rows: [{"key": n.lower(), "name": n, "self_reported_level": s, "verified_level": v} for n, s, v in rows]  # noqa: E731
    assert R.alignment(reqs, skills(("Python", "advanced", None)))["alignment_percent"] == 25.0  # self-reported counts half
    assert R.alignment(reqs, skills(("Python", None, "intermediate")))["alignment_percent"] == 50.0
    both = R.alignment(reqs, skills(("Python", None, "advanced"), ("SQL", None, "beginner")))
    assert both["alignment_percent"] == 100.0 and both["verified_percent"] == 100.0
    below = R.alignment(reqs, skills(("Python", None, "beginner")))["requirements"][0]
    assert below["status"] == "below_verified" and below["steps_to_target"] == 1
    assert R.alignment(reqs, [])["alignment_percent"] == 0.0


async def test_roles_alignment_and_history(authed, db):
    names = [r["name"] for r in (await authed.get(f"{L}/career/roles")).json()]
    assert {"Backend Developer", "Full Stack Developer", "AI Engineer", "AI Agent Engineer", "Data Engineer", "Software Engineer"} <= set(names)
    assert (await authed.put(f"{L}/career/roles/custom", json=MINI)).status_code == 200
    assert (await authed.put(f"{L}/career/roles/custom", json={**MINI, "name": "backend developer"})).status_code == 422  # clashes with a built-in
    await set_skills(authed, db, ("Python", "advanced", None))
    a = (await authed.get(f"{L}/career/alignment", params={"role": "mini role"})).json()
    assert (a["alignment_percent"], a["verified_percent"], a["met"], a["total"], a["changed_since_last"]) == (25.0, 0.0, 1, 2, None)
    assert "not an employer" in a["disclaimer"].lower()
    doc = await db.learning_profiles.find_one({})
    rows = doc["skills"]
    rows[0]["verified_level"] = "intermediate"
    await db.learning_profiles.update_one({"_id": doc["_id"]}, {"$set": {"skills": rows}})
    b = (await authed.get(f"{L}/career/alignment", params={"role": "Mini Role"})).json()
    assert (b["alignment_percent"], b["verified_percent"], b["changed_since_last"]) == (50.0, 50.0, 25.0)
    assert [h["alignment_percent"] for h in (await authed.get(f"{L}/career/roadmap", params={"role": "Mini Role"})).json()["history"]] == [25.0, 50.0]
    assert (await authed.get(f"{L}/career/alignment", params={"role": "Astronaut"})).status_code == 404
    assert (await authed.delete(f"{L}/career/roles/custom/Mini Role")).status_code == 204
    assert (await authed.delete(f"{L}/career/roles/custom/Mini Role")).status_code == 404


async def test_the_career_roadmap_orders_gaps_and_can_create_goals(authed, db):
    await authed.put(f"{L}/career/roles/custom", json=MINI)
    await set_skills(authed, db, ("Python", "advanced", None))
    rm = (await authed.get(f"{L}/career/roadmap", params={"role": "Mini Role"})).json()
    assert [(s["requirement"], s["action"]) for s in rm["steps"]] == [("SQL", "learn"), ("Python", "verify")]
    made = await authed.post(f"{L}/career/roadmap/goals", json={"role": "Mini Role", "skills": ["SQL"]})
    assert made.status_code == 201 and made.json()["created"][0]["topic"] == "SQL" and made.json()["created"][0]["target_role"] == "Mini Role"
    again = await authed.post(f"{L}/career/roadmap/goals", json={"role": "Mini Role", "skills": ["SQL"]})
    assert again.json()["created"] == []  # not duplicated
    assert (await authed.post(f"{L}/career/roadmap/goals", json={"role": "Mini Role", "skills": ["Cooking"]})).status_code == 422
    assert len((await authed.get(f"{L}/goals")).json()["items"]) == 1


RESUME = ("Jane Doe, jane.doe@example.com, +1 415 555 0100. Built a REST API with FastAPI serving 2,000 requests per day. "
          "Wrote unit tests with pytest and deployed with Docker. Worked on various things at a company for some years.")


async def test_resume_feedback_must_quote_the_resume_and_contact_details_never_reach_the_model(authed, llm, db):
    await authed.put(f"{L}/career/roles/custom", json=MINI)
    llm.generated[ResumeDraft] = ResumeDraft(
        summary="Solid backend experience.",
        strengths=[PointDraft(point="Concrete API work", quote="Built a REST API with FastAPI serving 2,000 requests per day"),
                   PointDraft(point="Invented achievement", quote="Led a team of 40 engineers")],
        weaknesses=[PointDraft(point="Vague line", quote="Worked on various things", suggestion="Say what you built and the result")],
        suggestions=["Quantify results"], missing_for_role=["SQL"])
    r = await authed.post(f"{L}/career/resume-review", json={"text": RESUME, "role": "Mini Role"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [s["point"] for s in body["strengths"]] == ["Concrete API work"] and body["dropped_unsupported"] == 1
    assert body["weaknesses"][0]["suggestion"].startswith("Say what")
    assert "not a prediction" in body["note"] or "not a prediction of hiring" in body["note"]
    prompt = " ".join(str(m.content) for c in llm.calls if c["kind"] == "generate" for m in c["messages"])
    assert "jane.doe@example.com" not in prompt and "555 0100" not in prompt and "[email]" in prompt


async def test_resume_review_refuses_secrets_and_unknown_roles(authed, llm):
    bad = RESUME + " My password is hunter2 and card 4111 1111 1111 1111."
    assert (await authed.post(f"{L}/career/resume-review", json={"text": bad, "role": "Backend Developer"})).status_code == 422
    assert (await authed.post(f"{L}/career/resume-review", json={"text": RESUME, "role": "Wizard"})).status_code == 404


JOB = "We need a backend engineer with Python, SQL and Kubernetes experience. Nice to have: Rust. You will design APIs and mentor others on the team."


async def test_job_analysis_matches_against_the_users_real_skills(authed, llm, db):
    await set_skills(authed, db, ("Python", "advanced", "intermediate"), ("SQL", "beginner", None))
    llm.generated[JobDraft] = JobDraft(title="Backend engineer", seniority="mid", required_skills=["Python", "SQL", "Kubernetes"], preferred_skills=["Rust"],
                                       responsibilities=["Design APIs"])
    body = (await authed.post(f"{L}/career/job-analysis", json={"text": JOB})).json()
    assert [(r["skill"], r["status"]) for r in body["required"]] == [("Python", "verified"), ("SQL", "self_reported"), ("Kubernetes", "missing")]
    assert body["preferred"][0]["status"] == "missing" and body["coverage_percent"] == 37.5  # (1 + .5 + 0 + 0) / 4
    assert "hired" in body["note"]
    llm.generated[JobDraft] = JobDraft(title="Empty")
    assert (await authed.post(f"{L}/career/job-analysis", json={"text": JOB})).status_code == 422


async def test_career_data_is_private(authed, llm, db, make_client):
    await authed.put(f"{L}/career/roles/custom", json=MINI)
    bob = await make_client()
    await register(bob, email="bob@example.com", name="Bob Example")
    assert "Mini Role" not in [r["name"] for r in (await bob.get(f"{L}/career/roles")).json()]
    assert (await bob.get(f"{L}/career/alignment", params={"role": "Mini Role"})).status_code == 404


# ================================================================ interviews
def interview_draft(n: int = 4) -> InterviewDraft:
    return InterviewDraft(questions=[InterviewQuestionDraft(text=f"Question {i}?", topic=f"t{i}", strong_answer_covers=[f"point {i}"]) for i in range(1, n + 1)])


def eval_draft(**kw) -> AnswerEvalDraft:
    base = dict(scores=[DimensionScoreDraft(dimension="Technical Correctness", score=4, reason="Mostly right", evidence_quote="uses an index"),
                        DimensionScoreDraft(dimension="clarity", score=9, reason="clamped", evidence_quote="not in the answer"),
                        DimensionScoreDraft(dimension="vibes", score=5, reason="not a dimension")],
                strengths=[EvalPointDraft(point="Mentioned indexing", quote="uses an index"), EvalPointDraft(point="Invented", quote="never said this")],
                improvements=[EvalPointDraft(point="Explain the trade-offs"), EvalPointDraft(point="Be specific", quote="it is fast")],
                follow_up="What happens to writes?")
    base.update(kw)
    return AnswerEvalDraft(**base)


ANSWER = "I would add a table scan check first, and the query uses an index on the user column because it is fast for lookups."


async def start(client, llm, n=4):
    llm.generated[InterviewDraft] = interview_draft(n)
    r = await client.post(f"{L}/interviews", json={"role": "Backend Developer", "level": "intermediate", "kind": "technical", "count": 4})
    assert r.status_code == 201, r.text
    return r.json()


async def test_an_interview_hides_the_model_answers_until_it_is_finished(authed, llm):
    iv = await start(authed, llm)
    assert [q["id"] for q in iv["questions"]] == ["q1", "q2", "q3", "q4"] and iv["status"] == "in_progress"
    assert "strong_answer_covers" not in str(iv) and "point 1" not in str(iv)


async def test_answers_are_scored_from_the_candidates_own_words(authed, llm):
    iv = await start(authed, llm)
    llm.generated[AnswerEvalDraft] = eval_draft()
    r = await authed.post(f"{L}/interviews/{iv['id']}/answer", json={"question_id": "q1", "answer": ANSWER})
    assert r.status_code == 200, r.text
    body = r.json()
    dims = {d["dimension"]: d for d in body["dimensions"]}
    assert set(dims) == {"technical_correctness", "clarity"}  # the made-up dimension is gone
    assert (dims["technical_correctness"]["score"], dims["technical_correctness"]["quote_verified"]) == (4, True)
    assert (dims["clarity"]["score"], dims["clarity"]["evidence_quote"], dims["clarity"]["quote_verified"]) == (5, "", False)  # clamped; fake quote removed
    assert body["overall_percent"] == 90.0  # (4 + 5) / (5 * 2)
    assert [s["point"] for s in body["strengths"]] == ["Mentioned indexing"]  # a strength must be quotable
    assert [i["point"] for i in body["improvements"]] == ["Explain the trade-offs", "Be specific"] and body["improvements"][0]["quote"] == ""
    assert body["follow_up"] == {"id": "q5", "text": "What happens to writes?"}
    shown = (await authed.get(f"{L}/interviews/{iv['id']}")).json()
    assert len(shown["questions"]) == 5 and shown["questions"][4]["follow_up_of"] == "q1"


async def test_follow_ups_are_capped_and_never_chain(authed, llm):
    iv = await start(authed, llm)
    llm.generated[AnswerEvalDraft] = eval_draft()
    for qid in ("q1", "q2", "q3"):
        await authed.post(f"{L}/interviews/{iv['id']}/answer", json={"question_id": qid, "answer": ANSWER})
    shown = (await authed.get(f"{L}/interviews/{iv['id']}")).json()
    assert sum(1 for q in shown["questions"] if q["follow_up_of"]) == 2  # two follow-ups at most
    chained = await authed.post(f"{L}/interviews/{iv['id']}/answer", json={"question_id": "q5", "answer": ANSWER})
    assert chained.json()["follow_up"] is None  # a follow-up never gets its own follow-up


async def test_answers_are_one_per_question_and_secrets_are_refused(authed, llm):
    iv = await start(authed, llm)
    llm.generated[AnswerEvalDraft] = eval_draft()
    assert (await authed.post(f"{L}/interviews/{iv['id']}/answer", json={"question_id": "q1", "answer": ANSWER})).status_code == 200
    assert (await authed.post(f"{L}/interviews/{iv['id']}/answer", json={"question_id": "q1", "answer": ANSWER})).status_code == 409
    assert (await authed.post(f"{L}/interviews/{iv['id']}/answer", json={"question_id": "q9", "answer": ANSWER})).status_code == 404
    leak = await authed.post(f"{L}/interviews/{iv['id']}/answer", json={"question_id": "q2", "answer": "my password is hunter2 and the key is sk-abcdefghijklmnopqrstuvwxyz123456"})
    assert leak.status_code == 422 and len((await authed.get(f"{L}/interviews/{iv['id']}")).json()["answers"]) == 1


async def test_an_evaluation_with_no_valid_dimension_is_an_error_and_stores_nothing(authed, llm):
    iv = await start(authed, llm)
    llm.generated[AnswerEvalDraft] = AnswerEvalDraft(scores=[DimensionScoreDraft(dimension="vibes", score=3)])
    assert (await authed.post(f"{L}/interviews/{iv['id']}/answer", json={"question_id": "q1", "answer": ANSWER})).status_code >= 400
    assert (await authed.get(f"{L}/interviews/{iv['id']}")).json()["answers"] == []


async def test_finishing_computes_the_summary_and_reveals_the_notes(authed, llm):
    iv = await start(authed, llm)
    assert (await authed.post(f"{L}/interviews/{iv['id']}/finish")).status_code == 422  # nothing answered yet
    llm.generated[AnswerEvalDraft] = eval_draft(follow_up="")
    for qid in ("q1", "q2"):
        await authed.post(f"{L}/interviews/{iv['id']}/answer", json={"question_id": qid, "answer": ANSWER})
    done = (await authed.post(f"{L}/interviews/{iv['id']}/finish")).json()
    s = done["summary"]
    assert done["status"] == "completed" and s["overall_percent"] == 90.0 and s["answered"] == 2 and s["unanswered"] == 2
    assert s["dimension_averages"] == {"technical_correctness": 4.0, "clarity": 5.0} and s["weakest_dimension"] == "technical_correctness"
    assert "not an employer" in s["note"].lower() and done["questions"][0]["strong_answer_covers"] == ["point 1"]
    assert (await authed.post(f"{L}/interviews/{iv['id']}/finish")).json()["summary"] == s  # idempotent
    assert (await authed.post(f"{L}/interviews/{iv['id']}/answer", json={"question_id": "q3", "answer": ANSWER})).status_code == 422
    items = (await authed.get(f"{L}/interviews")).json()["items"]
    assert items[0]["status"] == "completed" and items[0]["overall_percent"] == 90.0


async def test_interview_questions_must_be_enough_and_roles_must_exist(authed, llm):
    llm.generated[InterviewDraft] = interview_draft(2)
    assert (await authed.post(f"{L}/interviews", json={"role": "Backend Developer", "count": 5})).status_code == 422
    assert (await authed.post(f"{L}/interviews", json={"role": "Wizard"})).status_code == 404


async def test_interviews_are_private(authed, llm, make_client):
    iv = await start(authed, llm)
    bob = await make_client()
    await register(bob, email="bob@example.com", name="Bob Example")
    llm.generated[AnswerEvalDraft] = eval_draft()
    for method, url, body in (("GET", f"{L}/interviews/{iv['id']}", None), ("POST", f"{L}/interviews/{iv['id']}/finish", None),
                              ("POST", f"{L}/interviews/{iv['id']}/answer", {"question_id": "q1", "answer": ANSWER})):
        r = await bob.request(method, url, **({"json": body} if body else {}))
        assert r.status_code == 404, (method, url)
    assert (await bob.get(f"{L}/interviews")).json()["items"] == []
