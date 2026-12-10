"""Module 6: Google Calendar — connecting (Calendar added to the Google connection), calendars, events, availability, the Calendar agent's tools,
and email action items turned into events. Google is replaced by in-memory fakes; the real request-building and parsing code still runs."""
from urllib.parse import parse_qs, urlparse

from app.calendar.google import SCOPE_CAL_EVENTS, SCOPE_CAL_READ, build_body, event_id_for, parse_event, EventWrite
from app.schemas.intent import Intent
from tests.api.test_assistant import chat
from tests.api.test_execution import plan_for
from tests.api.test_planner import set_timezone
from tests.fakes.fake_calendar import tomorrow
from tests.fakes.fake_mail import connect_account, state_from
from tests.fakes.fake_tools import step

C = "/api/v1/calendar"
CAL = Intent.CALENDAR
DAY = "2099-03-10"  # a fixed future Tuesday


async def connect_calendar(client, fake_mail, access="read_write", **params):
    r = await client.get(f"{C}/oauth/authorize", params={"access": access, **params})
    assert r.status_code == 200, r.text
    url = r.json()["authorization_url"]
    done = await client.get("/api/v1/email/oauth/gmail/callback", params={"code": "auth-code", "state": state_from(url)}, follow_redirects=False)
    assert done.status_code == 302, done.text
    return url, done.headers["location"]


# ---------------------------------------------------------------- pure helpers
def test_event_ids_are_valid_google_ids_and_stable():
    a, b = event_id_for("user:key-1"), event_id_for("user:key-1")
    assert a == b and a != event_id_for("user:key-2") and 5 <= len(a) <= 1024 and set(a) <= set("0123456789abcdefghijklmnopqrstuv")


def test_build_body_sends_local_wall_clock_with_the_zone_and_exclusive_all_day_end():
    from datetime import date, datetime
    timed = build_body(EventWrite(title="Sync", start_local=datetime(2099, 3, 10, 15, 0), end_local=datetime(2099, 3, 10, 15, 30), time_zone="Asia/Kolkata",
                                  reminders=[10], attendees=["a@x.com"]), patch=False)
    assert timed["start"] == {"dateTime": "2099-03-10T15:00:00", "timeZone": "Asia/Kolkata"} and timed["end"]["dateTime"] == "2099-03-10T15:30:00"
    assert timed["reminders"] == {"useDefault": False, "overrides": [{"method": "popup", "minutes": 10}]} and timed["attendees"] == [{"email": "a@x.com"}]
    allday = build_body(EventWrite(title="Holiday", all_day=True, start_date=date(2099, 3, 10)), patch=False)
    assert allday["start"] == {"date": "2099-03-10"} and allday["end"] == {"date": "2099-03-11"}
    patched = build_body(EventWrite(all_day=True, start_date=date(2099, 3, 10)), patch=True)
    assert patched["start"] == {"date": "2099-03-10", "dateTime": None}  # switching a timed event to all-day clears the time


def test_parse_event_reads_google_json_safely():
    ev = parse_event({"id": "e1", "summary": "Standup", "start": {"dateTime": "2099-03-10T09:30:00+05:30"}, "end": {"dateTime": "2099-03-10T09:45:00+05:30"},
                      "attendees": [{"email": "Bob@X.com", "responseStatus": "accepted"}, {"email": "room@resource.calendar.google.com", "resource": True}],
                      "conferenceData": {"entryPoints": [{"entryPointType": "video", "uri": "https://meet.google.com/x"}]}, "colorId": "11",
                      "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 5}]}}, "primary")
    assert ev.start.isoformat() == "2099-03-10T04:00:00+00:00" and [a.email for a in ev.attendees] == ["bob@x.com"]
    assert ev.meet_link == "https://meet.google.com/x" and ev.color == "#d50000" and ev.reminders == [5] and not ev.reminders_default
    assert parse_event({"id": "e2", "start": {"date": "2099-03-10"}, "end": {"date": "2099-03-11"}}, "c").title == "(No title)"


# ---------------------------------------------------------------- connecting
async def test_status_before_connecting_and_routes_need_a_connection(authed, fake_calendar):
    s = (await authed.get(f"{C}/status")).json()
    assert s["configured"] is True and s["connected"] is False and s["google_accounts"] == []
    r = await authed.get(f"{C}/events", params={"start": DAY})
    assert r.status_code == 409 and r.json()["error"]["code"] == "provider_not_connected" and "Connect it on the Calendar page" in r.json()["error"]["message"]


async def test_connecting_adds_calendar_scopes_to_a_new_google_connection_and_returns_to_calendar(authed, fake_mail, fake_calendar):
    url, location = await connect_calendar(authed, fake_mail)
    scopes = parse_qs(urlparse(url).query)  # the fake URL only echoes access; the provider call records the scopes requested
    assert scopes["access"] == ["read"] and fake_mail._extra == [SCOPE_CAL_READ, SCOPE_CAL_EVENTS]  # new account: read-only mail + Calendar
    assert location.endswith("/calendar?connected=1")
    s = (await authed.get(f"{C}/status")).json()
    assert s["connected"] is True and s["account"] == "me@example.com" and s["access"] == "read_write" and s["needs_reauth"] is False
    mail = (await authed.get("/api/v1/email/accounts")).json()["items"]
    assert len(mail) == 1 and mail[0]["access"] == "read"  # one Google connection, mail permission unchanged


async def test_adding_calendar_to_a_connected_gmail_account_keeps_its_mail_access(authed, fake_mail, fake_calendar):
    await connect_account(authed, fake_mail, access="read_write")
    assert (await authed.get(f"{C}/status")).json()["google_accounts"] == ["me@example.com"]
    url, _ = await connect_calendar(authed, fake_mail, access="read")
    assert parse_qs(urlparse(url).query)["access"] == ["read_write"] and fake_mail._extra == [SCOPE_CAL_READ]
    s = (await authed.get(f"{C}/status")).json()
    assert s["connected"] and s["access"] == "read"
    # reconnecting mail for that account keeps asking for Calendar, so it is never silently lost
    r = await authed.get("/api/v1/email/oauth/gmail/authorize", params={"access": "read_write", "login_hint": "me@example.com"})
    assert r.status_code == 200 and fake_mail._extra == [SCOPE_CAL_READ]


async def test_disconnecting_calendar_keeps_mail(authed, fake_mail, fake_calendar):
    await connect_calendar(authed, fake_mail)
    assert (await authed.delete(f"{C}/connection")).status_code == 204
    assert (await authed.get(f"{C}/status")).json()["connected"] is False
    assert len((await authed.get("/api/v1/email/accounts")).json()["items"]) == 1


async def test_another_user_never_sees_my_calendar(authed, make_client, fake_mail, fake_calendar):
    from tests.conftest import register
    await connect_calendar(authed, fake_mail)
    other = await make_client()
    await register(other, email="bob@example.com", name="Bob Example")
    assert (await other.get(f"{C}/status")).json()["connected"] is False
    assert (await other.get(f"{C}/events", params={"start": DAY})).status_code == 409


# ---------------------------------------------------------------- reading
async def test_events_are_merged_across_calendars_in_the_users_timezone(authed, fake_mail, fake_calendar):
    await set_timezone(authed, "Asia/Kolkata")
    await connect_calendar(authed, fake_mail)
    fake_calendar.add("me@example.com", "e1", "Design review", f"{DAY}T15:00:00", f"{DAY}T16:00:00", location="Room 4")
    fake_calendar.add("work@group.calendar.google.com", "e2", "Standup", f"{DAY}T09:30:00", f"{DAY}T09:45:00")
    fake_calendar.add("en.indian#holiday@group.v.calendar.google.com", "h1", "Holi", DAY, "2099-03-11")
    fake_calendar.add("me@example.com", "e3", "Next day", "2099-03-11T10:00:00", "2099-03-11T11:00:00")
    body = (await authed.get(f"{C}/events", params={"start": DAY})).json()
    assert [e["title"] for e in body["items"]] == ["Holi", "Standup", "Design review"] and body["time_zone"] == "Asia/Kolkata"
    review = body["items"][2]
    assert review["start"] == f"{DAY}T15:00+05:30" and review["location"] == "Room 4" and review["editable"] is True and review["calendar_name"] == "me@example.com"
    holi = body["items"][0]
    assert holi["all_day"] and holi["start"] == DAY and holi["editable"] is False and holi["color"] == "#0b8043"
    assert len(body["calendars"]) == 3 and body["calendars"][0]["primary"]
    only_work = (await authed.get(f"{C}/events", params={"start": DAY, "calendar_id": "work@group.calendar.google.com"})).json()
    assert [e["title"] for e in only_work["items"]] == ["Standup"]
    one = await authed.get(f"{C}/events/me@example.com/e1")
    assert one.status_code == 200 and one.json()["when"].endswith("15:00–16:00")
    bad = await authed.get(f"{C}/events", params={"start": "next tuesday"})
    assert bad.status_code == 422
    year = await authed.get(f"{C}/events", params={"start": "2099-01-01", "end": "2100-01-01"})  # the All events list: up to a year
    assert year.status_code == 200 and len(year.json()["items"]) == 4
    too_long = await authed.get(f"{C}/events", params={"start": "2099-01-01", "end": "2100-03-01"})
    assert too_long.status_code == 422 and "at most 366 days" in too_long.json()["error"]["message"]


# ---------------------------------------------------------------- writing
async def test_create_update_and_delete_an_event(authed, fake_mail, fake_calendar):
    await set_timezone(authed, "Asia/Kolkata")
    await connect_calendar(authed, fake_mail)
    r = await authed.post(f"{C}/events", json={"title": " Dentist ", "start": f"{DAY}T15:00", "duration_minutes": 45, "reminders": [30], "add_meet": True},
                          headers={"Idempotency-Key": "k1"})
    assert r.status_code == 201, r.text
    ev = r.json()
    assert ev["title"] == "Dentist" and ev["start"] == f"{DAY}T15:00+05:30" and ev["end"] == f"{DAY}T15:45+05:30" and ev["meet_link"]
    assert fake_calendar.last_body["start"] == {"dateTime": f"{DAY}T15:00:00", "timeZone": "Asia/Kolkata"} and fake_calendar.last_body["reminders"]["overrides"][0]["minutes"] == 30
    again = await authed.post(f"{C}/events", json={"title": "Dentist", "start": f"{DAY}T15:00"}, headers={"Idempotency-Key": "k1"})
    assert again.json()["id"] == ev["id"] and len(fake_calendar.store) == 1  # a retry never creates a duplicate
    moved = await authed.patch(f"{C}/events/me@example.com/{ev['id']}", json={"start": f"{DAY}T17:00"})
    assert moved.status_code == 200 and moved.json()["start"] == f"{DAY}T17:00+05:30" and moved.json()["end"] == f"{DAY}T17:45+05:30"  # length kept
    allday = await authed.patch(f"{C}/events/me@example.com/{ev['id']}", json={"all_day": True})
    assert allday.json()["all_day"] is True and allday.json()["start"] == DAY
    gone = await authed.delete(f"{C}/events/me@example.com/{ev['id']}")
    assert gone.status_code == 200 and gone.json()["title"] == "Dentist" and gone.json()["notified"] is False and not fake_calendar.store


async def test_guests_are_invited_and_validated(authed, fake_mail, fake_calendar):
    await connect_calendar(authed, fake_mail)
    bad = await authed.post(f"{C}/events", json={"title": "Sync", "start": f"{DAY}T10:00", "attendees": ["not-an-email"]})
    assert bad.status_code == 422 and "not a valid email" in bad.json()["error"]["message"]
    ok = await authed.post(f"{C}/events", json={"title": "Sync", "start": f"{DAY}T10:00", "attendees": "Bob@Example.com, amy@example.com"})
    assert ok.status_code == 201 and [a["email"] for a in ok.json()["attendees"]] == ["bob@example.com", "amy@example.com"]
    assert fake_calendar.calls[-1][0] == "insert" and fake_calendar.calls[-1][3] is True  # sendUpdates=all
    end_before = await authed.post(f"{C}/events", json={"title": "x", "start": f"{DAY}T10:00", "end": f"{DAY}T09:00"})
    assert end_before.status_code == 422 and "end after it starts" in end_before.json()["error"]["message"]


async def test_read_only_calendars_and_read_only_connections_cannot_be_changed(authed, fake_mail, fake_calendar):
    await connect_calendar(authed, fake_mail)
    r = await authed.post(f"{C}/events", json={"title": "x", "start": f"{DAY}T10:00", "calendar": "Holidays in India"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "calendar_scope_missing" and "only view" in r.json()["error"]["message"]
    await authed.delete(f"{C}/connection")
    await connect_calendar(authed, fake_mail, access="read")
    r = await authed.post(f"{C}/events", json={"title": "x", "start": f"{DAY}T10:00"})
    assert r.status_code == 403 and "read-only" in r.json()["error"]["message"]
    assert (await authed.get(f"{C}/events", params={"start": DAY})).status_code == 200


async def test_availability_finds_free_slots_and_conflicts(authed, fake_mail, fake_calendar):
    await set_timezone(authed, "Asia/Kolkata")
    await connect_calendar(authed, fake_mail)
    fake_calendar.add("me@example.com", "e1", "Design review", f"{DAY}T10:00:00", f"{DAY}T12:00:00")
    fake_calendar.add("work@group.calendar.google.com", "e2", "Lunch", f"{DAY}T13:00:00", f"{DAY}T14:00:00")
    out = (await authed.post(f"{C}/availability", json={"start": f"{DAY}T11:00", "duration_minutes": 60})).json()
    assert out["requested_slot_free"] is False and out["conflicts"] == ["Design review"]
    assert [(s["start"][11:16], s["end"][11:16]) for s in out["free"]] == [("09:00", "10:00"), ("12:00", "13:00"), ("14:00", "18:00")]
    free = (await authed.post(f"{C}/availability", json={"start": f"{DAY}T15:00", "duration_minutes": 30})).json()
    assert free["requested_slot_free"] is True and free["conflicts"] == []


# ---------------------------------------------------------------- the Calendar agent in chat
async def run(authed, llm, text, *steps, action=True):
    plan_for(llm, [CAL], *steps, action=action)
    r = await chat(authed, text)
    assert r.status_code == 200, r.text
    return r.json()


def test_the_calendar_agent_is_executable_with_real_tools(app):
    c = app.state.container
    assert c.agents.is_executable(CAL)
    actions = {s.action: s for s in c.tools.actions_for(CAL)}
    assert set(actions) == {"LIST_EVENTS", "GET_EVENT", "CREATE_EVENT", "UPDATE_EVENT", "CANCEL_EVENT", "CHECK_AVAILABILITY"}
    assert actions["CANCEL_EVENT"].category.value == "C" and all(s.requires_provider == "calendar" for s in actions.values())


async def test_chat_needs_a_connected_calendar(authed, fake_calendar, llm):
    body = await run(authed, llm, "What's on my calendar?", step("s1", "CALENDAR", "LIST_EVENTS"), action=False)
    assert body["execution"]["status"] == "FAILED" and "Calendar is not connected" in body["response"]


async def test_chat_lists_creates_and_checks_availability(authed, fake_mail, fake_calendar, llm):
    await set_timezone(authed, "Asia/Kolkata")
    await connect_calendar(authed, fake_mail)
    fake_calendar.add("me@example.com", "e1", "Design review", f"{tomorrow()}T10:00:00", f"{tomorrow()}T11:00:00", location="Room 4")
    listed = await run(authed, llm, "What's on tomorrow?", step("s1", "CALENDAR", "LIST_EVENTS", start=tomorrow()), action=False)
    assert listed["execution"]["status"] == "COMPLETED" and "Design review" in listed["response"] and "Room 4" in listed["response"]
    made = await run(authed, llm, "Book gym tomorrow at 7am for an hour", step("s1", "CALENDAR", "CREATE_EVENT", title="Gym", start=f"{tomorrow()}T07:00", duration_minutes="60"))
    assert made["execution"]["status"] == "COMPLETED" and "Added “Gym”" in made["response"] and made["execution"]["requires_confirmation"] is False
    avail = await run(authed, llm, "Am I free tomorrow at 10?", step("s1", "CALENDAR", "CHECK_AVAILABILITY", start=f"{tomorrow()}T10:00", duration_minutes="30"), action=False)
    assert "That time is taken (Design review)" in avail["response"]


async def test_inviting_guests_and_cancelling_wait_for_confirmation_bound_to_the_exact_event(authed, fake_mail, fake_calendar, llm):
    await connect_calendar(authed, fake_mail)
    invite = await run(authed, llm, "Set up a sync with bob@example.com tomorrow 3pm",
                       step("s1", "CALENDAR", "CREATE_EVENT", title="Sync", start=f"{tomorrow()}T15:00", attendees="bob@example.com"))
    assert invite["execution_status"] == "awaiting_confirmation" and not fake_calendar.store
    fake_calendar.add("me@example.com", "e9", "Quarterly planning", f"{tomorrow()}T11:00:00", f"{tomorrow()}T12:00:00")
    cancel = await run(authed, llm, "Cancel the quarterly planning", step("s1", "CALENDAR", "CANCEL_EVENT", event="quarterly planning"))
    assert cancel["execution_status"] == "awaiting_confirmation"
    ex = cancel["execution"]
    assert ex["steps"][0]["input"]["event_id"] == "e9" and "'Quarterly planning'" in ex["steps"][0]["description"]
    r = await authed.post(f"/api/v1/executions/{ex['id']}/confirm", json={"plan_hash": ex["plan_hash"]})
    assert r.status_code == 200, r.text
    assert ("me@example.com", "e9") not in fake_calendar.store


async def test_chat_reports_ambiguous_and_missing_events(authed, fake_mail, fake_calendar, llm):
    await connect_calendar(authed, fake_mail)
    fake_calendar.add("me@example.com", "a", "Team sync", f"{tomorrow()}T10:00:00", f"{tomorrow()}T10:30:00")
    fake_calendar.add("me@example.com", "b", "Team sync", f"{tomorrow(2)}T10:00:00", f"{tomorrow(2)}T10:30:00")
    amb = await run(authed, llm, "Move team sync to 11", step("s1", "CALENDAR", "UPDATE_EVENT", event="team sync", start=f"{tomorrow()}T11:00"))
    assert amb["response"].startswith("I found more than one match. Which one do you mean?") and "Team sync (" in amb["response"]
    narrowed = await run(authed, llm, "Move tomorrow's team sync to 11", step("s1", "CALENDAR", "UPDATE_EVENT", event="team sync", date=tomorrow(), start=f"{tomorrow()}T11:00"))
    assert narrowed["execution"]["status"] == "COMPLETED" and "11:00–11:30" in narrowed["response"]
    missing = await run(authed, llm, "Show the board meeting", step("s1", "CALENDAR", "GET_EVENT", event="board meeting"), action=False)
    assert "couldn't find an event" in missing["response"]


# ---------------------------------------------------------------- email action items -> events
async def test_an_email_action_item_becomes_a_calendar_event_once(authed, fake_mail, fake_calendar, db):
    from datetime import datetime, timezone
    from bson import ObjectId
    await connect_calendar(authed, fake_mail)
    user = (await authed.get("/api/v1/users/me")).json()
    conn = (await authed.get("/api/v1/email/accounts")).json()["items"][0]
    doc = {"user_id": ObjectId(user["id"]), "connection_id": ObjectId(conn["id"]), "dedupe_key": "k", "text": "Send the budget to Rahul", "kind": "task", "direction": "mine",
           "quote": "Please send the budget by Friday", "thread_id": "T1", "message_id": "m1", "account": "me@example.com", "deadline_text": "by Friday",
           "deadline_date": DAY, "status": "open", "created_at": datetime.now(timezone.utc)}
    item_id = str((await db.email_action_items.insert_one(doc)).inserted_id)
    r = await authed.post(f"/api/v1/email/action-items/{item_id}/to-event")
    assert r.status_code == 201, r.text
    assert r.json()["created"]["kind"] == "event" and r.json()["item"]["status"] == "converted" and "Google Calendar" in r.json()["note"]
    (_, eid), raw = next(iter(fake_calendar.store.items()))
    assert raw["summary"] == "Send the budget to Rahul" and raw["start"] == {"date": DAY}
    twice = await authed.post(f"/api/v1/email/action-items/{item_id}/to-event")
    assert twice.status_code == 409 and len(fake_calendar.store) == 1
