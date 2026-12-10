"""Planner module: plan my day (time-blocking around meetings), reschedule, reopen, steps, AI breakdown, overview, lists, timed plans."""
from datetime import datetime, timedelta, timezone

from app.schemas.intent import Intent
from app.schemas.planner import BreakDownDraft, StepDraft
from tests.api.test_assistant import chat
from tests.api.test_calendar import connect_calendar
from tests.api.test_execution import plan_for
from tests.conftest import register
from tests.fakes.fake_tools import step

P = Intent.PLANNER


def day(offset: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=offset)).strftime("%Y-%m-%d")


async def task(client, title, **fields):
    r = await client.post("/api/v1/tasks", json={"title": title, **fields})
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- plan my day
async def test_plan_day_fits_tasks_around_meetings_and_fixed_tasks_most_important_first(authed, fake_mail, fake_calendar):
    await connect_calendar(authed, fake_mail)
    d = day(1)
    fake_calendar.add("me@example.com", "m1", "Design review", f"{d}T10:00:00", f"{d}T11:00:00", tz="UTC")
    overdue = await task(authed, "Send invoice", due_date=day(-2))
    today = await task(authed, "Finish slides", due_date=d, estimate_minutes=45)
    await task(authed, "Call the bank", due_date=f"{d}T09:00")  # its own time: fixed, never moved
    high = await task(authed, "Fix login bug", priority="high", estimate_minutes=60)
    later = await task(authed, "Renew passport", due_date=day(20))  # due much later, medium: can wait
    r = await authed.post("/api/v1/planner/day-plan", json={"date": d, "start_time": "09:00", "end_time": "14:00"})
    assert r.status_code == 200, r.text
    plan = r.json()
    # 09:35-10:00 (25 min) is too short for any task, so work resumes after the meeting plus a 5-minute gap
    assert [(b["time"], b["title"], b["kind"], b["reason"]) for b in plan["blocks"]] == [
        ("09:00-09:30", "Call the bank", "fixed", None),
        ("10:00-11:00", "Design review", "event", None),
        ("11:05-11:35", "Send invoice", "task", "overdue"),
        ("11:40-12:25", "Finish slides", "task", "due that day"),
        ("12:30-13:30", "Fix login bug", "task", "high priority"),
    ]  # "Renew passport" (due in 20 days, medium) can wait and isn't planned
    assert plan["planned_minutes"] == 30 + 45 + 60 and plan["free_minutes"] == 25 + 25 and plan["unscheduled"] == []
    assert plan["calendar_checked"] is True and plan["window"] == "09:00-14:00"
    # the placed tasks now carry their time block
    slides = (await authed.get("/api/v1/tasks", params={"q": "slides"})).json()["items"][0]
    assert slides["scheduled"] and slides["scheduled"].endswith(next(b["time"] for b in plan["blocks"] if b["title"] == "Finish slides"))
    assert (await authed.get("/api/v1/planner/day-plan", params={"date": d})).json()["blocks"] == plan["blocks"]
    _ = (overdue, today, high, later)


async def test_replanning_replaces_the_plan_and_frees_tasks_that_no_longer_fit(authed):
    d = day(1)
    a = await task(authed, "Write report", due_date=d, estimate_minutes=60)
    b = await task(authed, "Review PR", due_date=d, estimate_minutes=60)
    await authed.post("/api/v1/planner/day-plan", json={"date": d, "start_time": "09:00", "end_time": "12:00"})
    second = (await authed.post("/api/v1/planner/day-plan", json={"date": d, "start_time": "09:00", "end_time": "10:00"})).json()
    placed = [x["title"] for x in second["blocks"] if x["kind"] == "task"]
    assert len(placed) == 1
    left = [u for u in second["unscheduled"]]
    assert len(left) == 1 and "longest free slot" in left[0]["reason"] or "no free time" in left[0]["reason"]
    items = {t["id"]: t for t in (await authed.get("/api/v1/tasks", params={"limit": 50})).json()["items"]}
    assert sum(1 for t in (items[a["id"]], items[b["id"]]) if t["scheduled"]) == 1
    assert "Google Calendar isn't set up" in " ".join(second["notes"]) or "Google Calendar wasn't checked" in " ".join(second["notes"])


async def test_plan_day_uses_the_users_working_hours_and_refuses_past_days(authed):
    await authed.patch("/api/v1/users/me", json={"preferences": {"planner_day_start": "07:30", "planner_day_end": "11:00"}})
    await task(authed, "Stretch", due_date=day(1))
    plan = (await authed.post("/api/v1/planner/day-plan", json={"date": day(1)})).json()
    assert plan["window"] == "07:30-11:00" and plan["blocks"][0]["time"] == "07:30-08:00"
    r = await authed.post("/api/v1/planner/day-plan", json={"date": day(-1)})
    assert r.status_code == 422 and "already passed" in r.json()["error"]["message"]
    assert (await authed.patch("/api/v1/users/me", json={"preferences": {"planner_day_start": "7am"}})).status_code == 422


async def test_no_plan_yet_is_a_clear_404(authed):
    r = await authed.get("/api/v1/planner/day-plan", params={"date": day(3)})
    assert r.status_code == 404 and r.json()["error"]["code"] == "day_plan_not_found"


async def test_plans_are_private(authed, make_client):
    await task(authed, "Secret task", due_date=day(1))
    await authed.post("/api/v1/planner/day-plan", json={"date": day(1)})
    other = await make_client()
    await register(other, email="bob@example.com", name="Bob Example")
    assert (await other.get("/api/v1/planner/day-plan", params={"date": day(1)})).status_code == 404
    mine = (await other.post("/api/v1/planner/day-plan", json={"date": day(1)})).json()
    assert [b for b in mine["blocks"] if b["kind"] == "task"] == []


async def test_chat_plan_my_day_returns_the_timeline(authed, llm):
    await task(authed, "Prepare demo", due_date=day(1), estimate_minutes=90)
    plan_for(llm, [P], step("s1", "PLANNER", "PLAN_DAY", date=day(1), start_time="09:00", end_time="12:00"), action=True)
    body = (await chat(authed, "Plan my day tomorrow from 9 to 12")).json()
    assert body["execution"]["status"] == "COMPLETED", body
    assert "Plan for" in body["response"] and "09:00-10:30  Prepare demo - due that day" in body["response"]
    assert "1h 30m of tasks planned" in body["response"]


# ---------------------------------------------------------------- reschedule, reopen, steps, breakdown
async def test_reschedule_moves_overdue_tasks_keeping_their_time_of_day(authed, llm):
    await task(authed, "Pay rent", due_date=day(-3))
    await task(authed, "Team update", due_date=f"{day(-1)}T15:30")
    await task(authed, "Not overdue", due_date=day(5))
    r = await authed.post("/api/v1/tasks/reschedule", json={"which": "overdue", "to_date": day(1)})
    assert r.status_code == 200, r.text
    moved = {t["title"]: t for t in r.json()["moved"]}
    assert set(moved) == {"Pay rent", "Team update"}
    assert moved["Team update"]["due_at"].startswith(f"{day(1)}T15:30") and moved["Pay rent"]["due_date_only"] is True
    assert not any(t["overdue"] for t in moved.values())
    plan_for(llm, [P], step("s1", "PLANNER", "RESCHEDULE_TASKS", which="overdue", to_date=day(2)), action=True)
    body = (await chat(authed, "Move my overdue tasks to the day after tomorrow")).json()
    assert body["response"] == "There were no tasks to move."


async def test_reopen_and_checklist_steps(authed):
    t = await task(authed, "Plan trip", subtasks="Book flights; Book hotel")
    assert [s["title"] for s in t["subtasks"]] == ["Book flights", "Book hotel"] and not any(s["done"] for s in t["subtasks"])
    sid = t["subtasks"][0]["id"]
    t2 = (await authed.patch(f"/api/v1/tasks/{t['id']}/subtasks/{sid}", json={"done": True})).json()
    assert t2["subtasks"][0]["done"] is True
    t3 = (await authed.post(f"/api/v1/tasks/{t['id']}/subtasks", json={"title": "Get visa"})).json()
    assert [s["title"] for s in t3["subtasks"]][-1] == "Get visa"
    t4 = (await authed.delete(f"/api/v1/tasks/{t['id']}/subtasks/{sid}")).json()
    assert [s["title"] for s in t4["subtasks"]] == ["Book hotel", "Get visa"]
    assert (await authed.patch(f"/api/v1/tasks/{t['id']}/subtasks/nope", json={"done": True})).status_code == 404
    done = (await authed.post(f"/api/v1/tasks/{t['id']}/complete")).json()
    assert done["status"] == "done" and done["completed_at"]
    again = (await authed.post(f"/api/v1/tasks/{t['id']}/reopen")).json()
    assert again["status"] == "open" and again["completed_at"] is None


async def test_break_down_adds_ai_steps_and_an_estimate(authed, llm):
    t = await task(authed, "Write the annual report")
    llm.generated[BreakDownDraft] = BreakDownDraft(steps=[StepDraft(title="Collect last year's numbers", minutes=45),
                                                          StepDraft(title="Draft the summary", minutes=60), StepDraft(title="  ", minutes=5),
                                                          StepDraft(title="Send for review", minutes=1000)])
    r = await authed.post(f"/api/v1/tasks/{t['id']}/break-down", json={"steps": 5})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [s["title"] for s in body["subtasks"]] == ["Collect last year's numbers", "Draft the summary", "Send for review"]
    assert body["estimate_minutes"] == 45 + 60 + 240  # each step's minutes are capped at 4 hours
    prompt = " ".join(str(m.content) for m in llm.calls[-1]["messages"])
    assert "<task>" in prompt and "Write the annual report" in prompt


async def test_chat_break_down_lists_the_steps(authed, llm):
    await task(authed, "Move house")
    llm.generated[BreakDownDraft] = BreakDownDraft(steps=[StepDraft(title="Book movers", minutes=20), StepDraft(title="Pack books", minutes=90)])
    plan_for(llm, [P], step("s1", "PLANNER", "BREAK_DOWN_TASK", task="move house"), action=True)
    body = (await chat(authed, "Break moving house into steps")).json()
    assert body["response"].startswith("Broke 'Move house' into steps (AI-suggested, about 110 min in total):")
    assert "1. Book movers" in body["response"]


# ---------------------------------------------------------------- overview, lists, timed plans
async def test_overview_counts_and_focus(authed, llm):
    await task(authed, "Overdue thing", due_date=day(-1))
    done = await task(authed, "Done thing")
    await authed.post(f"/api/v1/tasks/{done['id']}/complete")
    await task(authed, "Urgent no date", priority="high")
    await task(authed, "Someday", priority="low")
    o = (await authed.get("/api/v1/planner/overview")).json()
    assert (o["overdue"], o["done_today"], o["done_this_week"], o["open_total"]) == (1, 1, 1, 3)
    assert [t["title"] for t in o["focus"]] == ["Overdue thing", "Urgent no date"]
    plan_for(llm, [P], step("s1", "PLANNER", "GET_PLANNER_OVERVIEW"), action=False)
    body = (await chat(authed, "What's on my plate today?")).json()
    assert "1 overdue, 1 done today" in body["response"] and "Focus on:" in body["response"]


async def test_lists_filter_and_search(authed):
    await task(authed, "Quarterly report", list_name="Work")
    await task(authed, "Buy paint", list_name="Home")
    await task(authed, "Weekly report")
    assert (await authed.get("/api/v1/task-lists")).json()["items"] == ["Home", "Work"]
    work = (await authed.get("/api/v1/tasks", params={"list": "Work"})).json()
    assert [t["title"] for t in work["items"]] == ["Quarterly report"]
    found = (await authed.get("/api/v1/tasks", params={"q": "report"})).json()
    assert {t["title"] for t in found["items"]} == {"Quarterly report", "Weekly report"}
    t = (await authed.get("/api/v1/tasks", params={"q": "paint"})).json()["items"][0]
    cleared = (await authed.patch(f"/api/v1/tasks/{t['id']}", json={"clear_due": True, "list_name": "Garden"})).json()
    assert cleared["list_name"] == "Garden" and cleared["due"] is None


async def test_create_plan_keeps_the_times_the_user_gave(authed, llm):
    plan_for(llm, [P], step("s1", "PLANNER", "CREATE_PLAN", title="Tomorrow", period="day", start_date=day(1),
                            items="07:00 Gym; 09:00 Deep work until 12; Errands"), action=True)
    body = (await chat(authed, "Plan my day tomorrow: gym at 7, deep work 9 to 12, then errands")).json()
    assert body["execution"]["status"] == "COMPLETED", body
    items = {t["title"]: t for t in (await authed.get("/api/v1/tasks", params={"limit": 50})).json()["items"]}
    assert items["Gym"]["due_at"].startswith(f"{day(1)}T07:00") and items["Gym"]["due_date_only"] is False
    assert items["Deep work until 12"]["due_at"].startswith(f"{day(1)}T09:00")
    assert items["Errands"]["due_date_only"] is True
