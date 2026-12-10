"""Reminder delivery (scheduler -> notifications), the notification bell API, reminders and tasks on the calendar (agenda), and the optional mirror
of reminders into Google Calendar."""
from datetime import datetime, timedelta, timezone

from tests.api.test_calendar import connect_calendar
from tests.api.test_planner import set_timezone
from tests.conftest import register

R, N = "/api/v1/reminders", "/api/v1/notifications"


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M")


async def remind(client, message, **body):
    r = await client.post(R, json={"message": message, **body})
    assert r.status_code == 201, r.text
    return r.json()


def sched(app):
    return app.state.container.reminder_scheduler


# ---------------------------------------------------------------- delivery
async def test_a_due_one_time_reminder_is_delivered_exactly_once(app, authed, db):
    soon = datetime.now(timezone.utc) + timedelta(hours=1)
    await remind(authed, "Call mom", frequency="once", remind_at=soon.isoformat())
    assert (await sched(app).tick(now=soon - timedelta(minutes=1)))["reminders"] == 0  # not yet
    assert (await sched(app).tick(now=soon + timedelta(seconds=5)))["reminders"] == 1
    assert (await sched(app).tick(now=soon + timedelta(minutes=1)))["reminders"] == 0  # never twice
    body = (await authed.get(N)).json()
    assert body["unread"] == 1 and body["items"][0]["title"] == "Reminder: Call mom" and body["items"][0]["kind"] == "reminder"
    assert (await authed.get(R, params={"status": "all"})).json()["items"][0]["status"] == "completed"


async def test_recurring_reminders_move_on_and_a_missed_one_alerts_once(app, authed, db):
    await set_timezone(authed, "Asia/Kolkata")
    await remind(authed, "Drink water", frequency="daily", at_time="16:00")
    doc = await db.reminders.find_one({})
    first = doc["next_run_at"]
    await sched(app).tick(now=first + timedelta(seconds=1))
    after = await db.reminders.find_one({})
    assert after["next_run_at"] - first == timedelta(days=1) and after["status"] == "active"
    # the server was down for three days: one alert, then the next future occurrence
    await sched(app).tick(now=after["next_run_at"] + timedelta(days=3, hours=1))
    items = (await authed.get(N)).json()["items"]
    assert len(items) == 2 and "Was due" in (items[0]["body"] or "") and "Next:" in items[0]["body"]
    assert (await db.reminders.find_one({}))["next_run_at"] > after["next_run_at"] + timedelta(days=3)


async def test_timed_tasks_alert_when_due_but_date_only_tasks_do_not(app, authed):
    due = datetime.now(timezone.utc) + timedelta(hours=2)
    assert (await authed.post("/api/v1/tasks", json={"title": "Submit report", "due_date": due.isoformat()})).status_code == 201
    assert (await authed.post("/api/v1/tasks", json={"title": "Someday", "due_date": (due + timedelta(days=1)).date().isoformat()})).status_code == 201
    out = await sched(app).tick(now=due + timedelta(minutes=1))
    assert out["tasks"] == 1 and (await sched(app).tick(now=due + timedelta(minutes=2)))["tasks"] == 0
    assert (await authed.get(N)).json()["items"][0]["title"] == "Task due: Submit report"


async def test_notifications_can_be_read_cleared_and_are_private(app, authed, make_client):
    soon = datetime.now(timezone.utc) + timedelta(minutes=30)
    for m in ("A", "B"):
        await remind(authed, m, frequency="once", remind_at=soon.isoformat())
    await sched(app).tick(now=soon + timedelta(seconds=1))
    items = (await authed.get(N)).json()["items"]
    assert (await authed.post(f"{N}/{items[0]['id']}/read")).status_code == 204
    assert (await authed.get(N)).json()["unread"] == 1
    assert (await authed.post(f"{N}/read-all")).json() == {"marked": 1}
    other = await make_client()
    await register(other, email="bob@example.com", name="Bob Example")
    assert (await other.get(N)).json() == {"items": [], "unread": 0}
    assert (await other.post(f"{N}/{items[0]['id']}/read")).status_code == 404
    assert (await authed.delete(f"{N}/{items[1]['id']}")).status_code == 204


# ---------------------------------------------------------------- calendar views
async def test_reminders_and_tasks_appear_on_the_calendar_agenda(authed):
    await set_timezone(authed, "Asia/Kolkata")
    await remind(authed, "Team standup", frequency="weekly", day="Monday", at_time="09:30")
    await remind(authed, "Dentist", frequency="once", remind_at="2099-03-10T10:00")
    await authed.post("/api/v1/tasks", json={"title": "File taxes", "due_date": "2099-03-12"})
    await authed.post("/api/v1/tasks", json={"title": "Call bank", "due_date": "2099-03-11T15:00"})
    items = (await authed.get("/api/v1/planner/agenda", params={"start": "2099-03-09", "end": "2099-03-23"})).json()["items"]
    titles = [(i["kind"], i["title"], i["start"]) for i in items]
    assert ("reminder", "Team standup", "2099-03-09T09:30+05:30") in titles and ("reminder", "Team standup", "2099-03-16T09:30+05:30") in titles
    assert ("reminder", "Dentist", "2099-03-10T10:00+05:30") in titles
    assert ("task", "File taxes", "2099-03-12") in titles and next(i for i in items if i["title"] == "File taxes")["all_day"] is True
    assert ("task", "Call bank", "2099-03-11T15:00+05:30") in titles
    bad = await authed.get("/api/v1/planner/agenda", params={"start": "2099-03-09", "end": "2101-03-09"})
    assert bad.status_code == 422


# ---------------------------------------------------------------- Google Calendar mirror
async def test_reminders_can_be_mirrored_into_google_calendar(authed, fake_mail, fake_calendar):
    await set_timezone(authed, "Asia/Kolkata")
    off = (await authed.post(f"{R}/calendar-sync", json={"enabled": True})).json()
    assert off["synced"] == 0 and "Connect Google Calendar" in off["note"]  # no Calendar yet: nothing added, and it says why
    await connect_calendar(authed, fake_mail)
    await remind(authed, "Pay rent", frequency="monthly", day="1", at_time="10:00")
    assert len(fake_calendar.store) == 1  # the setting is on, so a new reminder is added straight away
    (_, eid), raw = next(iter(fake_calendar.store.items()))
    assert raw["summary"] == "Reminder: Pay rent" and raw["recurrence"] == ["RRULE:FREQ=MONTHLY"]
    assert raw["reminders"] == {"useDefault": False, "overrides": [{"method": "popup", "minutes": 0}]}
    agenda = (await authed.get("/api/v1/planner/agenda", params={"start": "2099-01-01", "end": "2099-12-31"})).json()["items"]
    assert not any(i["title"] == "Pay rent" for i in agenda)  # shown by Google Calendar, not twice
    rid = (await authed.get(R)).json()["items"][0]["id"]
    await authed.post(f"{R}/{rid}/cancel")
    assert fake_calendar.store == {}  # cancelling the reminder removes its event
    await remind(authed, "Water plants", frequency="daily", at_time="08:00")
    off = (await authed.post(f"{R}/calendar-sync", json={"enabled": False})).json()
    assert off == {"enabled": False, "synced": 1, "note": None} and fake_calendar.store == {}
    again = (await authed.post(f"{R}/calendar-sync", json={"enabled": True})).json()
    assert again["synced"] == 1 and len(fake_calendar.store) == 1  # turning it on adds the existing active reminders


async def test_a_calendar_failure_never_breaks_the_reminder(authed, fake_mail, fake_calendar):
    from app.core.errors import CalendarUnavailableError
    await connect_calendar(authed, fake_mail)
    await authed.post(f"{R}/calendar-sync", json={"enabled": True})
    fake_calendar.fail = CalendarUnavailableError()
    created = await remind(authed, "Stretch", frequency="daily", at_time="18:00")
    assert created["status"] == "active"
