"""Module 4 Phase 1: learning profile and goal extensions."""
import asyncio

import pytest

from tests.api.test_learning import L, goal, run
from tests.conftest import register
from tests.fakes.fake_tools import step

P = "/api/v1/learning/profile"
G = "/api/v1/learning/goals"


async def make(client, **body):
    r = await client.post(P, json=body)
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- create / read
async def test_profile_is_created_with_self_reported_skills_and_no_verified_levels(authed):
    p = await make(authed, experience_level="Intermediate", target_roles=["Backend Developer"],
                   skills=[{"name": "Python", "level": "advanced"}, {"name": "  sql ", "level": None}],
                   courses=[{"title": "CS50", "completed_on": "2024-05-01"}], projects=[{"name": "Blog API", "technologies": ["FastAPI"]}])
    assert p["experience_level"] == "intermediate" and p["target_roles"] == ["Backend Developer"]
    py = next(s for s in p["skills"] if s["name"] == "Python")
    assert (py["self_reported_level"], py["verified"], py["verified_level"], py["evidence_count"]) == ("advanced", False, None, 0)
    assert next(s for s in p["skills"] if s["name"] == "sql")["self_reported_level"] is None  # no level is never invented
    assert p["verified_skills"] == 0 and "self-reported" in p["note"]
    assert p["history"][-1]["kind"] == "profile_created"
    assert (await authed.get(P)).json()["id"] == p["id"]


async def test_reading_before_creating_is_a_clear_404(authed):
    r = await authed.get(P)
    assert r.status_code == 404 and r.json()["error"]["code"] == "learning_profile_not_found"


async def test_a_second_profile_is_refused_and_racing_creates_produce_one(authed):
    results = await asyncio.gather(*[authed.post(P, json={"skills": [{"name": "Go"}]}) for _ in range(5)])
    codes = sorted(r.status_code for r in results)
    assert codes.count(201) == 1 and codes.count(409) == 4, codes
    assert (await authed.post(P, json={})).json()["error"]["code"] == "learning_profile_exists"


async def test_an_empty_profile_is_allowed(authed):
    p = await make(authed)
    assert p["skills"] == [] and p["experience_level"] is None


# ---------------------------------------------------------------- update
async def test_patch_adds_updates_removes_and_records_history(authed):
    await make(authed, skills=[{"name": "Python", "level": "beginner"}])
    r = await authed.patch(P, json={"skills": [{"name": "python", "level": "intermediate"}, {"name": "Docker"}], "target_roles": ["AI Engineer", "AI Engineer"],
                                    "experience_level": "advanced", "preferences": {"learning_style": "hands-on", "hours_per_week": 6}})
    assert r.status_code == 200, r.text
    p = r.json()
    assert [s["name"] for s in p["skills"]] == ["Python", "Docker"]  # same skill matched case-insensitively, not duplicated
    assert p["skills"][0]["self_reported_level"] == "intermediate" and p["target_roles"] == ["AI Engineer"]
    assert p["preferences"] == {"learning_style": "hands-on", "hours_per_week": 6}
    kinds = [h["kind"] for h in p["history"]]
    assert {"skill_updated", "skill_added", "roles_changed", "experience_changed", "preferences_changed"} <= set(kinds)

    corrected = (await authed.patch(P, json={"remove_skills": ["docker"], "clear_experience_level": True,
                                             "preferences": {"learning_style": None}})).json()
    assert [s["name"] for s in corrected["skills"]] == ["Python"] and corrected["experience_level"] is None
    assert corrected["preferences"] == {"hours_per_week": 6}  # only the cleared field went away


async def test_unchanged_and_empty_patches(authed):
    await make(authed, skills=[{"name": "Python", "level": "beginner"}])
    before = (await authed.get(P)).json()
    same = (await authed.patch(P, json={"skills": [{"name": "Python", "level": "beginner"}]})).json()
    assert same["updated_at"] == before["updated_at"] and len(same["history"]) == len(before["history"])  # nothing changed, nothing logged
    assert (await authed.patch(P, json={})).status_code == 422
    assert (await authed.patch(P, json={"remove_skills": ["Rust"]})).status_code == 422
    assert (await authed.patch(P, json={"experience_level": "advanced", "clear_experience_level": True})).status_code == 422


async def test_courses_and_projects_dedupe_and_can_be_removed_by_words(authed):
    await make(authed)
    await authed.patch(P, json={"add_courses": [{"title": "Intro to ML"}, {"title": "intro to ml"}, {"title": "Intro to SQL"}],
                                "add_projects": [{"name": "Weather bot"}]})
    p = (await authed.get(P)).json()
    assert [c["title"] for c in p["courses"]] == ["Intro to ML", "Intro to SQL"] and len(p["projects"]) == 1
    assert (await authed.patch(P, json={"remove_courses": ["Intro"]})).status_code == 422  # ambiguous: two matches
    r = await authed.patch(P, json={"remove_courses": ["SQL"], "remove_projects": ["weather"]})
    assert r.status_code == 200 and [c["title"] for c in r.json()["courses"]] == ["Intro to ML"] and r.json()["projects"] == []


async def test_future_course_dates_and_bad_levels_are_rejected(authed):
    await make(authed)
    assert (await authed.patch(P, json={"add_courses": [{"title": "X", "completed_on": "2999-01-01"}]})).status_code == 422
    assert (await authed.patch(P, json={"skills": [{"name": "Python", "level": "wizard"}]})).status_code == 422


async def test_secrets_are_refused_and_nothing_is_stored(authed):
    await make(authed)
    r = await authed.patch(P, json={"preferences": {"notes": "my password is hunter2 and card 4111 1111 1111 1111"}})
    assert r.status_code == 422
    assert (await authed.post("/api/v1/learning/profile", json={})).status_code == 409
    assert (await authed.get(P)).json()["preferences"] == {}


async def test_a_failed_create_leaves_no_profile_behind(authed):
    r = await authed.post(P, json={"skills": [{"name": "Python", "level": "wizard"}]})
    assert r.status_code == 422
    assert (await authed.get(P)).status_code == 404


async def test_concurrent_edits_to_different_skills_are_all_kept(authed):
    await make(authed)
    names = [f"skill{n}" for n in range(8)]
    results = await asyncio.gather(*[authed.patch(P, json={"skills": [{"name": n, "level": "beginner"}]}) for n in names])
    assert all(r.status_code == 200 for r in results), [r.text for r in results if r.status_code != 200]
    assert sorted(s["name"] for s in (await authed.get(P)).json()["skills"]) == sorted(names)


# ---------------------------------------------------------------- verified levels are not user-settable
async def test_verified_level_cannot_be_set_through_the_profile_and_survives_self_edits(authed, db):
    await make(authed, skills=[{"name": "Python", "level": "beginner", "verified_level": "advanced"}])
    assert (await authed.get(P)).json()["skills"][0]["verified_level"] is None  # extra fields are ignored
    doc = await db.learning_profiles.find_one({})
    skills = doc["skills"]
    skills[0]["verified_level"], skills[0]["evidence_count"] = "intermediate", 5  # what a future assessment would store
    await db.learning_profiles.update_one({"_id": doc["_id"]}, {"$set": {"skills": skills}})
    after = (await authed.patch(P, json={"skills": [{"name": "Python", "level": "advanced"}]})).json()["skills"][0]
    assert (after["self_reported_level"], after["verified_level"], after["verified"], after["evidence_count"]) == ("advanced", "intermediate", True, 5)


# ---------------------------------------------------------------- ownership
async def test_profiles_are_private_to_their_owner(authed, make_client):
    await make(authed, skills=[{"name": "Secret Skill"}])
    bob = await make_client()
    assert (await register(bob, email="bob@example.com", name="Bob Example")).status_code == 201
    assert (await bob.get(P)).status_code == 404
    assert (await bob.patch(P, json={"skills": [{"name": "X"}]})).status_code == 404  # PATCH never creates; and never touches Alice's
    mine = await bob.post(P, json={})
    assert mine.status_code == 201 and mine.json()["skills"] == []
    assert [s["name"] for s in (await authed.get(P)).json()["skills"]] == ["Secret Skill"]


async def test_profile_routes_require_login(client):
    assert (await client.get(P)).status_code == 401
    assert (await client.post(P, json={})).status_code == 401


# ---------------------------------------------------------------- goals
async def test_goals_carry_role_skills_and_priority_and_can_be_updated(authed):
    r = await authed.post(G, json={"topic": "LangGraph", "level": "intermediate", "target_role": "AI Agent Engineer",
                                   "skills": ["Python", "python", "Graphs"], "priority": "HIGH"})
    assert r.status_code == 201, r.text
    g = r.json()
    assert (g["target_role"], g["skills"], g["priority"]) == ("AI Agent Engineer", ["Python", "Graphs"], "high")
    patched = await authed.patch(f"{G}/{g['id']}", json={"priority": "low", "skills": ["Python"], "target_date": "2027-03-01"})
    assert patched.status_code == 200, patched.text
    assert (patched.json()["priority"], patched.json()["skills"], patched.json()["target_date"]) == ("low", ["Python"], "2027-03-01")
    cleared = (await authed.patch(f"{G}/{g['id']}", json={"clear_target_date": True})).json()
    assert cleared["target_date"] is None
    assert (await authed.patch(f"{G}/{g['id']}", json={})).status_code == 422
    archived = (await authed.patch(f"{G}/{g['id']}", json={"status": "archived"})).json()
    assert archived["status"] == "archived" and (await authed.get(G)).json()["items"] == []
    assert (await authed.patch(f"{G}/{g['id']}", json={"status": "active"})).json()["status"] == "active"  # reopened by id


async def test_goals_created_before_module_4_still_load(authed, db):
    from app.utils.time import utcnow
    user = await db.users.find_one({})
    await db.learning_goals.insert_one({"user_id": user["_id"], "topic": "Old goal", "level": None, "status": "active", "roadmap": None,
                                        "study_plan": None, "created_at": utcnow(), "updated_at": utcnow()})
    items = (await authed.get(G)).json()["items"]
    assert items[0]["topic"] == "Old goal" and items[0]["skills"] == [] and items[0]["target_role"] is None


async def test_another_users_goal_cannot_be_updated(authed, make_client):
    g = (await authed.post(G, json={"topic": "Mine"})).json()
    bob = await make_client()
    await register(bob, email="bob@example.com", name="Bob Example")
    assert (await bob.patch(f"{G}/{g['id']}", json={"priority": "low"})).status_code == 404
    assert (await authed.get(G)).json()["items"][0]["priority"] is None


# ---------------------------------------------------------------- chat tools
async def test_the_assistant_records_only_what_the_user_states_and_creates_the_profile_on_first_use(authed, llm):
    body = await run(authed, llm, "I know Python at an intermediate level and I want to become a backend developer",
                     step("s1", "LEARNING", "UPDATE_LEARNING_PROFILE", skills="Python: intermediate; SQL",
                          target_roles="Backend Developer"))
    assert body["execution"]["status"] == "COMPLETED", body
    p = (await authed.get(P)).json()
    assert [(k["name"], k["self_reported_level"], k["verified"]) for k in p["skills"]] == [("Python", "intermediate", False), ("SQL", None, False)]
    assert p["target_roles"] == ["Backend Developer"]
    shown = await run(authed, llm, "What is in my learning profile?", step("s1", "LEARNING", "GET_LEARNING_PROFILE"), action=False)
    assert "self-reported" in str(shown["execution"]) and "Python" in str(shown["execution"])


async def test_asking_for_the_profile_before_one_exists_is_handled(authed, llm):
    body = await run(authed, llm, "Show my learning profile", step("s1", "LEARNING", "GET_LEARNING_PROFILE"), action=False)
    assert body["execution"]["status"] != "COMPLETED"
    assert "learning_profile_not_found" in str(body["execution"]) or "profile" in str(body["execution"]).lower()


async def test_the_assistant_can_update_a_goal(authed, llm):
    await goal(authed, llm, "Rust")
    body = await run(authed, llm, "Make my Rust goal high priority", step("s1", "LEARNING", "UPDATE_LEARNING_GOAL", goal="Rust", priority="high"))
    assert body["execution"]["status"] == "COMPLETED", body
    assert (await authed.get(G)).json()["items"][0]["priority"] == "high"


async def test_a_level_word_that_is_not_a_level_is_refused_not_guessed(authed, llm):
    body = await run(authed, llm, "I am an expert in Python", step("s1", "LEARNING", "UPDATE_LEARNING_PROFILE", skills="Python: expert"))
    assert body["execution"]["status"] != "COMPLETED"
    assert (await authed.get(P)).status_code == 404  # nothing was created


def test_skill_text_parsing():
    from app.schemas.learning_profile import parse_skill
    assert (parse_skill("Python: intermediate").name, parse_skill("Python: intermediate").level) == ("Python", "intermediate")
    assert parse_skill("Go (ADVANCED)").level == "advanced"
    assert parse_skill("SQL").level is None
    assert parse_skill("Node - js").name == "Node - js"
    with pytest.raises(ValueError):
        parse_skill("Python: expert")


def test_chat_input_becomes_a_patch_without_verified_fields():
    from app.schemas.learning_profile import ProfileToolIn
    patch = ProfileToolIn(skills="Python: beginner; SQL", target_roles="AI Engineer; Backend Developer", courses="CS50", learning_style="visual").to_patch()
    assert [(x.name, x.level) for x in patch.skills] == [("Python", "beginner"), ("SQL", None)]
    assert patch.target_roles == ["AI Engineer", "Backend Developer"] and patch.preferences.learning_style == "visual"
    assert [c.title for c in patch.add_courses] == ["CS50"]


async def test_an_empty_target_role_clears_it(authed):
    g = (await authed.post(G, json={"topic": "Rust", "target_role": "Backend Developer"})).json()
    cleared = (await authed.patch(f"{G}/{g['id']}", json={"target_role": ""})).json()
    assert cleared["target_role"] is None
    assert (await authed.patch(f"{G}/{g['id']}", json={"target_role": "  "})).json()["target_role"] is None  # already clear: no stored blank
