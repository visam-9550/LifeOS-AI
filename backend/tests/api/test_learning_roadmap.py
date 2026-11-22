"""Module 4 Phases 3-4: structured roadmaps (versions, gaps, schedule), lessons, completion, progress overview."""
import asyncio

import pytest

from app.core.errors import LLMProviderError
from app.schemas.learning_roadmap import (CheckDraft, CodeExampleDraft, LessonContentDraft, LessonDraft, ModuleDraft, PhaseDraft,
                                          RoadmapPlanDraft, SkillTargetDraft)
from tests.conftest import register

G = "/api/v1/learning/goals"
R = "/api/v1/learning/roadmaps"
P = "/api/v1/learning/profile"


def plan(extra_prereq: str | None = None, modules: int = 2) -> RoadmapPlanDraft:
    mods = [ModuleDraft(title=f"Module {n}", objectives=[f"Understand {n}"], exercises=["Practice"], completion_criteria=["Can explain it"],
                        prerequisites=[f"Module {n - 1}"] if n > 1 else [],
                        lessons=[LessonDraft(title=f"Lesson {n}.{k}", estimated_minutes=60, concepts=["c"]) for k in (1, 2)])
            for n in range(1, modules + 1)]
    if extra_prereq:
        mods[0].prerequisites = [extra_prereq]  # points at a later module: must be dropped
    return RoadmapPlanDraft(summary="A plan.", required_skills=[SkillTargetDraft(name="Python", target_level="intermediate"),
                                                                 SkillTargetDraft(name="SQL", target_level="beginner")],
                            phases=[PhaseDraft(title="Foundations", modules=mods)])


def lesson_content(**kw) -> LessonContentDraft:
    base = dict(objective="Learn closures", explanation="A closure captures variables.", why_it_matters="Used everywhere.",
                use_case="Counters", workflow="define > return > call", steps=["Define outer", "Return inner"],
                code_examples=[CodeExampleDraft(title="Counter", language="python", code="def f():\n    pass", explanation="Shows capture")],
                expected_output="1 2 3", common_errors=["Forgetting nonlocal"], debugging_exercise="Fix the counter.", assignment="Write a timer.",
                knowledge_check=[CheckDraft(question=f"Q{n}?", options=["a", "b", "c", "d"], answer_index=1, explanation=f"E{n}") for n in (1, 2)],
                completion_criteria=["Explains capture"])
    base.update(kw)
    return LessonContentDraft(**base)


async def goal(client, topic="Python", **extra):
    r = await client.post(G, json={"topic": topic, **extra})
    assert r.status_code == 201, r.text
    return r.json()


async def build(client, llm, topic="Python", draft=None, **extra):
    g = await goal(client, topic, **extra)
    llm.generated[RoadmapPlanDraft] = draft or plan()
    r = await client.post(f"{R}/v2", json={"goal": g["id"]})
    assert r.status_code == 201, r.text
    return g, r.json()


# ---------------------------------------------------------------- generation
async def test_a_roadmap_is_validated_and_structured(authed, llm):
    _, rm = await build(authed, llm, draft=plan(extra_prereq="Module 2"))
    assert (rm["version"], rm["status"], rm["origin"]) == (1, "active", "generated")
    mods = rm["phases"][0]["modules"]
    assert [m["id"] for m in mods] == ["m1", "m2"] and mods[0]["prerequisites"] == []  # the forward reference was dropped
    assert mods[1]["prerequisites"] == ["Module 1"]
    assert mods[0]["lessons"][0]["id"].endswith(":l1") and mods[1]["lessons"][1]["id"].endswith(":l4")
    assert rm["progress"] == {"lessons_total": 4, "lessons_done": 0, "lessons_skipped": 0, "modules_done": 0, "modules_total": 2, "percent": 0.0}
    assert "AI-generated" in rm["note"]


async def test_gap_analysis_uses_the_real_profile_and_marks_unverified_claims(authed, llm):
    await authed.post(P, json={"skills": [{"name": "Python", "level": "advanced"}]})
    _, rm = await build(authed, llm)
    gaps = {g["skill"]: g for g in rm["gap_analysis"]}
    assert (gaps["Python"]["status"], gaps["Python"]["source"], gaps["Python"]["current_level"]) == ("met_self_reported", "self_reported", "advanced")
    assert (gaps["SQL"]["status"], gaps["SQL"]["source"], gaps["SQL"]["steps_to_target"]) == ("gap", "none", 1)


async def test_the_schedule_is_arithmetic_over_the_lessons(authed, llm):
    _, rm = await build(authed, llm, hours_per_week=2, target_date="2099-01-01")
    s = rm["schedule"]
    assert (s["total_hours"], s["weekly_hours"], s["weeks_needed"], s["fits_target"]) == (4.0, 2, 2, True)
    _, tight = await build(authed, llm, topic="Rust", hours_per_week=1, target_date="2000-01-01")
    assert tight["schedule"]["fits_target"] is False and "later date" in tight["schedule"]["note"]
    _, none = await build(authed, llm, topic="Go")
    assert none["schedule"]["weeks_needed"] is None and "weekly study hours" in none["schedule"]["note"]


async def test_unusable_drafts_are_refused(authed, llm):
    g = await goal(authed)
    llm.generated[RoadmapPlanDraft] = RoadmapPlanDraft(phases=[PhaseDraft(title="x", modules=[ModuleDraft(title="Only", lessons=[LessonDraft(title="L")])])])
    assert (await authed.post(f"{R}/v2", json={"goal": g["id"]})).status_code == 422
    llm.generated[RoadmapPlanDraft] = LLMProviderError()
    assert (await authed.post(f"{R}/v2", json={"goal": g["id"]})).status_code == 502
    assert (await authed.get(R)).json()["items"] == []  # nothing half-stored


async def test_a_goal_that_does_not_exist_is_a_404(authed, llm):
    llm.generated[RoadmapPlanDraft] = plan()
    assert (await authed.post(f"{R}/v2", json={"goal": "nothing like it"})).status_code == 404


# ---------------------------------------------------------------- versions
async def test_regenerating_keeps_every_version_and_inherits_progress_by_lesson_title(authed, llm):
    g, v1 = await build(authed, llm)
    lesson = v1["phases"][0]["modules"][0]["lessons"][0]
    assert (await authed.post(f"/api/v1/learning/lessons/{lesson['id']}/complete", json={})).status_code == 200
    llm.generated[RoadmapPlanDraft] = plan(modules=3)  # newer plan still contains "Lesson 1.1"
    v2 = (await authed.post(f"{R}/v2", json={"goal": g["id"]})).json()
    assert (v2["version"], v2["supersedes"]) == (2, v1["id"])
    assert v2["phases"][0]["modules"][0]["lessons"][0]["completed"] is True and v2["progress"]["lessons_done"] == 1
    old = (await authed.get(f"{R}/{v1['id']}")).json()
    assert old["status"] == "superseded"
    items = (await authed.get(R, params={"goal": g["id"]})).json()["items"]
    assert [i["version"] for i in items] == [2, 1] and [i["status"] for i in items] == ["active", "superseded"]


async def test_concurrent_generations_never_share_a_version_number(authed, llm):
    g = await goal(authed)
    llm.generated[RoadmapPlanDraft] = plan()
    results = await asyncio.gather(*[authed.post(f"{R}/v2", json={"goal": g["id"]}) for _ in range(4)])
    versions = sorted(r.json()["version"] for r in results if r.status_code == 201)
    assert len(versions) == len(set(versions)) and all(r.status_code in (201, 409) for r in results), [r.status_code for r in results]


# ---------------------------------------------------------------- edit
async def test_notes_archive_and_skipping_lessons(authed, llm):
    _, rm = await build(authed, llm)
    lid = rm["phases"][0]["modules"][0]["lessons"][1]["id"]
    r = await authed.patch(f"{R}/{rm['id']}", json={"notes": "  my   note ", "skip_lessons": [lid]})
    body = r.json()
    assert r.status_code == 200 and body["notes"] == "my note"
    assert body["progress"]["lessons_skipped"] == 1 and body["phases"][0]["modules"][0]["lessons"][1]["skipped"] is True
    assert (await authed.patch(f"{R}/{rm['id']}", json={"skip_lessons": ["l99"]})).status_code == 422
    assert (await authed.patch(f"{R}/{rm['id']}", json={"unskip_lessons": [lid]})).json()["progress"]["lessons_skipped"] == 0
    assert (await authed.patch(f"{R}/{rm['id']}", json={"archived": True})).json()["status"] == "archived"


# ---------------------------------------------------------------- lessons
async def test_lessons_are_generated_once_with_the_full_structure_and_hide_the_key(authed, llm):
    _, rm = await build(authed, llm)
    lid = rm["phases"][0]["modules"][0]["lessons"][0]["id"]
    llm.generated[LessonContentDraft] = lesson_content()
    first = await authed.get(f"/api/v1/learning/lessons/{lid}")
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["objective"] and body["code_examples"][0]["language"] == "python" and body["debugging_exercise"] and body["assignment"]
    assert [q["options"][0]["key"] for q in body["knowledge_check"]] == ["A", "A"] and "answer_index" not in first.text
    assert "not run" in body["note"] or "were not run" in body["note"]
    calls = sum(1 for c in llm.calls if c["kind"] == "generate")
    await authed.get(f"/api/v1/learning/lessons/{lid}")
    assert sum(1 for c in llm.calls if c["kind"] == "generate") == calls  # cached, not regenerated


async def test_concurrent_first_views_store_one_lesson(authed, llm, db):
    _, rm = await build(authed, llm)
    lid = rm["phases"][0]["modules"][0]["lessons"][0]["id"]
    llm.generated[LessonContentDraft] = lesson_content()
    results = await asyncio.gather(*[authed.get(f"/api/v1/learning/lessons/{lid}") for _ in range(4)])
    assert all(r.status_code == 200 for r in results) and await db.learning_lessons.count_documents({}) == 1


async def test_a_lesson_without_substance_is_refused(authed, llm):
    _, rm = await build(authed, llm)
    llm.generated[LessonContentDraft] = lesson_content(objective="", explanation="")
    assert (await authed.get(f"/api/v1/learning/lessons/{rm['phases'][0]['modules'][0]['lessons'][0]['id']}")).status_code == 422


async def test_invalid_knowledge_check_questions_are_dropped(authed, llm):
    _, rm = await build(authed, llm)
    bad = [CheckDraft(question="two options", options=["a", "b"], answer_index=0), CheckDraft(question="ok", options=list("abcd"), answer_index=2)]
    llm.generated[LessonContentDraft] = lesson_content(knowledge_check=bad)
    body = (await authed.get(f"/api/v1/learning/lessons/{rm['phases'][0]['modules'][0]['lessons'][0]['id']}")).json()
    assert [q["question"] for q in body["knowledge_check"]] == ["ok"]


async def test_completion_is_recorded_once_and_the_check_is_scored_by_rule(authed, llm):
    _, rm = await build(authed, llm)
    lid = rm["phases"][0]["modules"][0]["lessons"][0]["id"]
    llm.generated[LessonContentDraft] = lesson_content()
    await authed.get(f"/api/v1/learning/lessons/{lid}")
    done = await authed.post(f"/api/v1/learning/lessons/{lid}/complete", json={"answers": {"1": "B", "2": "A"}})
    body = done.json()
    assert done.status_code == 200 and body["check_percent"] == 50.0 and body["verified_by_check"] is False and body["roadmap_percent"] == 25.0
    assert [(c["number"], c["correct"]) for c in body["check_results"]] == [(1, True), (2, False)] and body["check_results"][1]["correct_answer"] == "B. b"
    again = (await authed.post(f"/api/v1/learning/lessons/{lid}/complete", json={"answers": {"1": "B", "2": "B"}})).json()
    assert again["already_completed"] is True and again["roadmap_percent"] == 25.0
    shown = (await authed.get(f"{R}/{rm['id']}")).json()
    assert shown["progress"]["lessons_done"] == 1 and shown["phases"][0]["modules"][0]["lessons"][0]["completed"] is True


async def test_completing_without_answering_is_allowed_and_not_verified(authed, llm):
    _, rm = await build(authed, llm)
    lid = rm["phases"][0]["modules"][0]["lessons"][0]["id"]
    body = (await authed.post(f"/api/v1/learning/lessons/{lid}/complete", json={})).json()
    assert body["check_percent"] is None and body["verified_by_check"] is False


async def test_finishing_every_lesson_completes_the_module_and_roadmap(authed, llm):
    _, rm = await build(authed, llm, draft=plan(modules=2))
    for m in rm["phases"][0]["modules"]:
        for les in m["lessons"]:
            await authed.post(f"/api/v1/learning/lessons/{les['id']}/complete", json={})
    shown = (await authed.get(f"{R}/{rm['id']}")).json()
    assert shown["progress"]["percent"] == 100.0 and shown["progress"]["modules_done"] == 2 and shown["phases"][0]["modules"][0]["completed"] is True


# ---------------------------------------------------------------- overview
async def test_overview_is_computed_only_from_what_the_user_did(authed, llm):
    empty = (await authed.get("/api/v1/learning/overview")).json()
    assert (empty["streak_days"], empty["assessments_taken"], empty["verified_skills"], empty["roadmaps"]) == (0, 0, 0, [])
    _, rm = await build(authed, llm)
    await authed.post(f"/api/v1/learning/lessons/{rm['phases'][0]['modules'][0]['lessons'][0]['id']}/complete", json={})
    o = (await authed.get("/api/v1/learning/overview")).json()
    assert o["streak_days"] == 1 and o["active_days_last_30"] == 1 and o["roadmaps"][0]["percent"] == 25.0 and len(o["goals"]) == 1
    assert o["recent"][0]["kind"] == "lesson_completed"


# ---------------------------------------------------------------- ownership
async def test_roadmaps_and_lessons_are_private(authed, llm, make_client):
    g, rm = await build(authed, llm)
    lid = rm["phases"][0]["modules"][0]["lessons"][0]["id"]
    bob = await make_client()
    await register(bob, email="bob@example.com", name="Bob Example")
    llm.generated[LessonContentDraft] = lesson_content()
    for method, url, body in (("GET", f"{R}/{rm['id']}", None), ("PATCH", f"{R}/{rm['id']}", {"notes": "x"}),
                              ("GET", f"/api/v1/learning/lessons/{lid}", None), ("POST", f"/api/v1/learning/lessons/{lid}/complete", {}),
                              ("POST", f"{R}/v2", {"goal": g["id"]})):
        r = await bob.request(method, url, **({"json": body} if body is not None else {}))
        assert r.status_code == 404, (method, url, r.status_code)
    assert (await bob.get(R)).json()["items"] == []
    assert (await authed.get(f"{R}/{rm['id']}")).json()["notes"] == ""
