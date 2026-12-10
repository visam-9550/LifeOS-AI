"""Time-blocking rules (pure functions) and the small parsers the Planner agent relies on."""
from datetime import datetime, timedelta, timezone

import pytest

from app.schemas.planner import PlanDayIn, TaskCreateIn
from app.services.day_scheduler import Busy, Candidate, free_intervals, round_up, schedule
from app.services.planner_service import _timed_item

D = datetime(2030, 6, 10, tzinfo=timezone.utc)  # a Monday


def at(h: int, m: int = 0) -> datetime:
    return D.replace(hour=h, minute=m)


def task(tid: str, minutes: int = 30, priority: str = "medium", due: datetime | None = None, must: bool = False, age: int = 0) -> Candidate:
    return Candidate(tid, tid, minutes, priority, due, D - timedelta(days=age), must)


def test_free_time_skips_busy_blocks_and_keeps_a_gap_after_them():
    free = free_intervals(at(9), at(12), [Busy(at(10), at(11), "Standup")])
    assert free == [(at(9), at(10)), (at(11, 5), at(12))]


def test_most_important_tasks_go_first_and_never_overlap_meetings():
    busy = [Busy(at(10), at(11), "Design review")]
    tasks = [task("low no date", priority="low"), task("overdue", due=D - timedelta(days=2), must=True),
             task("due today", due=at(23, 59), must=True), task("high no date", priority="high", must=True)]
    out = schedule(at(9), at(13), busy, tasks)
    placed = [(b.title, b.start.strftime("%H:%M"), b.end.strftime("%H:%M"), b.reason) for b in out.blocks]
    # 09:35-10:00 is only 25 min, so the 30-min "due today" task waits until after the meeting (plus the 5-min gap)
    assert placed == [("overdue", "09:00", "09:30", "overdue"), ("Design review", "10:00", "11:00", None),
                      ("due today", "11:05", "11:35", "due today"), ("high no date", "11:40", "12:10", "high priority"),
                      ("low no date", "12:15", "12:45", "low priority")]
    assert out.unscheduled == [] and out.free_minutes == 25 + 10  # 09:35-10:00 and 12:50-13:00


def test_tasks_never_run_into_a_meeting():
    busy = [Busy(at(10), at(11), "Design review")]
    out = schedule(at(9), at(12), busy, [task("a", due=D - timedelta(days=1), must=True), task("b", must=True, priority="high"),
                                          task("c", priority="low")])
    tasks = [b for b in out.blocks if b.kind == "task"]
    for b in tasks:
        assert b.end <= at(10) or b.start >= at(11, 5), b
    assert [b.title for b in tasks] == ["a", "b"] and out.deferred == 1  # "c" (low priority) doesn't fit before noon: counted, not listed


def test_a_task_longer_than_any_free_slot_is_listed_with_the_reason_and_optional_ones_are_just_counted():
    busy = [Busy(at(10), at(11), "Meeting")]
    out = schedule(at(9), at(12), busy, [task("big", minutes=120, must=True, priority="high"), task("later", minutes=120, priority="low")])
    assert [b for b in out.blocks if b.kind == "task"] == []
    assert [(c.title, why) for c, why in out.unscheduled] == [("big", "needs 120 min but the longest free slot left is 60 min")]
    assert out.deferred == 1 and out.free_minutes == 115


def test_fixed_time_tasks_are_shown_and_respected():
    busy = [Busy(at(9), at(9, 30), "Call the bank", kind="task", ref="t1")]
    out = schedule(at(9), at(10), busy, [task("write", minutes=20, must=True)])
    assert [(b.kind, b.title, b.start.strftime("%H:%M")) for b in out.blocks] == [("fixed", "Call the bank", "09:00"), ("task", "write", "09:35")]


def test_round_up_to_the_next_quarter_hour():
    assert round_up(at(9, 1)) == at(9, 15) and round_up(at(9, 15)) == at(9, 15) and round_up(at(9, 52)) == at(10, 0)


@pytest.mark.parametrize("item, expected", [
    ("07:00 Gym", ("07:00", "Gym")), ("7am Gym", ("07:00", "Gym")), ("1:30 pm - Lunch", ("13:30", "Lunch")),
    ("12am Night shift", ("00:00", "Night shift")), ("3 things to buy", (None, "3 things to buy")), ("Errands", (None, "Errands")),
])
def test_plan_items_keep_the_time_the_user_gave(item, expected):
    t, title = _timed_item(item)
    assert ((t.strftime("%H:%M") if t else None), title) == expected


def test_task_estimates_and_steps_are_read_from_text():
    t = TaskCreateIn(title="Report", estimate_minutes="1h 30m", subtasks="Outline; Draft\nReview", list_name="  ")
    assert (t.estimate_minutes, t.subtasks, t.list_name) == (90, ["Outline", "Draft", "Review"], None)
    assert TaskCreateIn(title="x", estimate_minutes="45 min").estimate_minutes == 45
    with pytest.raises(ValueError):
        TaskCreateIn(title="x", estimate_minutes="2")
    assert PlanDayIn(start_time="8:30", end_time="17:00").start_time == "08:30"
