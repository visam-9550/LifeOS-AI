"""Time-blocking: fit tasks into the free time of one day. Pure functions (no I/O), so the rules are easy to test and explain.

Rules:
  * The day runs from the user's working hours (default 09:00-18:00); for today it starts at the next quarter hour from now.
  * Busy time is never used: calendar meetings, fixed-time tasks and anything else passed in as busy. A short gap is kept between blocks.
  * Tasks are placed most-important-first: overdue (oldest first), then due on the day, then due within 3 days, then by priority, then oldest.
  * Each task takes its estimate (30 minutes when unknown) and goes into the earliest free slot it fits. A task longer than every free slot
    is left out with a reason, never squeezed or split.
"""
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

DEFAULT_MINUTES = 30
GAP_MINUTES = 5
PRIORITY_RANK = {"high": 0, "medium": 1, "low": 2}


@dataclass(frozen=True)
class Busy:
    start: datetime
    end: datetime
    title: str
    kind: str = "event"  # event | task (a task with a fixed time)
    ref: str | None = None


@dataclass(frozen=True)
class Candidate:
    task_id: str
    title: str
    minutes: int
    priority: str
    due_at: datetime | None
    created_at: datetime
    must: bool  # overdue / due on the day / high priority: say so if it doesn't fit


@dataclass
class Slot:
    kind: str  # task | event | fixed
    start: datetime
    end: datetime
    title: str
    ref: str | None = None
    reason: str | None = None  # why this task got this place ("overdue", "due today", ...)


@dataclass
class Schedule:
    blocks: list[Slot] = field(default_factory=list)  # tasks placed by the planner, plus the busy items, in time order
    unscheduled: list[tuple[Candidate, str]] = field(default_factory=list)  # (task, why it was left out)
    deferred: int = 0  # optional tasks that simply didn't fit (not worth listing)
    free_minutes: int = 0  # free time left after planning


def midnight_after(t: datetime) -> datetime:
    """The end of t's calendar day, in t's own timezone."""
    return datetime.combine(t.date() + timedelta(days=1), time(0, 0), t.tzinfo)


def order(candidates: list[Candidate], day_start: datetime, day_end: datetime) -> list[Candidate]:
    def key(c: Candidate):
        if c.due_at and c.due_at < day_start:
            bucket = 0  # overdue
        elif c.due_at and c.due_at < midnight_after(day_start):  # due on the day (date-only tasks are due at the end of it)
            bucket = 1
        elif c.due_at and c.due_at < day_start + timedelta(days=3):
            bucket = 2
        else:
            bucket = 3
        return (bucket, PRIORITY_RANK.get(c.priority, 1), c.due_at or datetime.max.replace(tzinfo=day_start.tzinfo), c.created_at)
    return sorted(candidates, key=key)


def reason_for(c: Candidate, day_start: datetime, day_end: datetime) -> str:
    if c.due_at and c.due_at < day_start:
        return "overdue"
    if c.due_at and c.due_at < midnight_after(day_start):
        return "due today"
    if c.due_at and c.due_at < day_start + timedelta(days=3):
        return "due soon"
    return f"{c.priority} priority"


def free_intervals(start: datetime, end: datetime, busy: list[Busy], gap: int = GAP_MINUTES) -> list[tuple[datetime, datetime]]:
    """The parts of [start, end) not covered by busy time (each busy item padded by `gap` minutes after it)."""
    pad = timedelta(minutes=gap)
    spans = sorted((max(b.start, start), min(b.end + pad, end)) for b in busy if b.end > start and b.start < end)
    free, cursor = [], start
    for s, e in spans:
        if s > cursor:
            free.append((cursor, s))
        cursor = max(cursor, e)
    if cursor < end:
        free.append((cursor, end))
    return [(s, e) for s, e in free if e - s >= timedelta(minutes=5)]


def schedule(day_start: datetime, day_end: datetime, busy: list[Busy], candidates: list[Candidate], gap: int = GAP_MINUTES) -> Schedule:
    free = free_intervals(day_start, day_end, busy, gap)
    out = Schedule()
    for c in order(candidates, day_start, day_end):
        need = timedelta(minutes=c.minutes)
        for i, (s, e) in enumerate(free):
            if e - s >= need:
                out.blocks.append(Slot("task", s, s + need, c.title, c.task_id, reason_for(c, day_start, day_end)))
                rest = s + need + timedelta(minutes=gap)
                free[i] = (rest, e)
                if e - rest < timedelta(minutes=5):
                    free.pop(i)
                break
        else:
            if c.must:
                biggest = max((int((e - s).total_seconds() // 60) for s, e in free), default=0)
                why = ("no free time is left on this day" if biggest == 0
                       else f"needs {c.minutes} min but the longest free slot left is {biggest} min")
                out.unscheduled.append((c, why))
            else:
                out.deferred += 1
    for b in busy:
        if b.end > day_start and b.start < day_end:
            out.blocks.append(Slot("event" if b.kind == "event" else "fixed", b.start, b.end, b.title, b.ref))
    out.blocks.sort(key=lambda b: (b.start, b.kind != "event"))
    out.free_minutes = sum(int((e - s).total_seconds() // 60) for s, e in free)
    return out


def round_up(t: datetime, minutes: int = 15) -> datetime:
    extra = (-(t.minute % minutes)) % minutes
    t = t.replace(second=0, microsecond=0) + timedelta(minutes=extra)
    return t
