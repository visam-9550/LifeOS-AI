"""Follow-up tracking and communication insights.

Both work from a BOUNDED scan of recent mail (never the whole mailbox) and report the bound. Follow-up detection is rule-based on real conversations:
a thread is "waiting on you" when its newest message is someone else's and old enough, "waiting on them" when the newest message is yours and asks something.
A follow-up reminder is created only when the user asks, and at most one per thread however often it is analysed (unique tracked item).
"""
import asyncio
import re
from collections import Counter
from datetime import timedelta
from typing import Any

from bson import ObjectId

from app.core.config import Settings
from app.core.errors import EmailStateError
from app.mail.providers.base import Message, SearchQuery, Thread
from app.repositories.owned import OwnedRepository
from app.schemas import mail_extras as x
from app.services.mail.action_service import ActionService
from app.services.mail.audit_log import MailAudit
from app.services.mail.search_service import SearchService, check_id
from app.utils.time import utcnow

SCAN_MESSAGES = 40
MAX_THREADS = 15
AUTOMATED = re.compile(r"(no-?reply|do-?not-?reply|notifications?|mailer-daemon|newsletter|alerts?|updates?)@", re.I)
ASKS = re.compile(r"\?|\b(please|could you|can you|let me know|would you|kindly|waiting for|get back to me|confirm)\b", re.I)
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def is_automated(m: Message) -> bool:
    return bool(m.list_unsubscribe or (m.sender and AUTOMATED.search(m.sender.email)))


def classify_thread(thread: Thread, me: str, days: int, now) -> x.FollowUpItem | None:
    last = thread.messages[-1]
    if last.date is None or (now - last.date).days < days or is_automated(last):
        return None
    mine = bool(last.sender and last.sender.email == me.lower())
    if mine and not ASKS.search(last.body_text or ""):
        return None  # my last message did not ask for anything: nobody is waiting
    if mine:
        others = [a for a in last.to if a.email != me.lower()]
        party = others[0].display() if others else None
    else:
        party = last.sender.display() if last.sender else None
    return x.FollowUpItem(thread_id=thread.id, subject=last.subject or thread.messages[0].subject, other_party=party, direction="they_owe" if mine else "you_owe", last_message_id=last.id,
                          last_message_date=last.date, days_waiting=(now - last.date).days, snippet=" ".join((last.body_text or last.snippet)[:160].split()))


class FollowUpService:
    def __init__(self, settings: Settings, search: SearchService, actions: ActionService, audit_log: MailAudit) -> None:
        self._s = settings
        self._search = search
        self._actions = actions
        self._audit = audit_log

    async def overview(self, user_id: ObjectId, *, days: int, account_hint: str | None = None) -> x.FollowUpsOut:
        now = utcnow()
        after = (now.date() - timedelta(days=45)).isoformat()
        account, inbox, more_a = await self._search.collect(user_id, SearchQuery(folder="inbox", after=after, page_size=30), max_items=SCAN_MESSAGES, account_hint=account_hint)
        _, sent, more_b = await self._search.collect(user_id, SearchQuery(folder="sent", after=after, page_size=30), max_items=SCAN_MESSAGES, account_hint=str(account.connection_id))
        newest: dict[str, Any] = {}
        for s in [*inbox, *sent]:
            if s.thread_id not in newest or (s.date and newest[s.thread_id].date and s.date > newest[s.thread_id].date):
                newest[s.thread_id] = s
        order = sorted(newest.values(), key=lambda s: s.date.timestamp() if s.date else 0, reverse=True)
        more = more_a or more_b or len(order) > MAX_THREADS
        picked = order[:MAX_THREADS]
        gate = asyncio.Semaphore(5)

        async def load(tid: str) -> Thread:
            async with gate:
                _, t = await self._search.get_thread(user_id, tid, str(account.connection_id))
                return t
        threads = await asyncio.gather(*(load(s.thread_id) for s in picked))
        reminded = await self._actions.followup_thread_ids(user_id, account.connection_id)
        items = [i for t in threads if (i := classify_thread(t, account.email, days, now))]
        for i in items:
            i.has_reminder = i.thread_id in reminded
        mine = await self._actions.open_commitments(user_id)
        today = now.date().isoformat()
        commitments = [x.CommitmentItem(id=str(c["_id"]), text=c["text"], thread_id=c["thread_id"], deadline_text=c.get("deadline_text"), deadline_date=c.get("deadline_date"),
                                        overdue=bool(c.get("deadline_date") and c["deadline_date"] < today)) for c in mine if c["account"] == account.email]
        commitments.sort(key=lambda c: (not c.overdue, c.deadline_date or "9999"))
        return x.FollowUpsOut(account=account.email, days=days, awaiting_your_reply=sorted([i for i in items if i.direction == "you_owe"], key=lambda i: -i.days_waiting),
                              awaiting_their_reply=sorted([i for i in items if i.direction == "they_owe"], key=lambda i: -i.days_waiting), your_open_commitments=commitments[:15],
                              scanned_threads=len(picked), more_exist=more)

    async def remind(self, user_id: ObjectId, thread_id: str, remind_at: str, account_hint: str | None = None) -> x.RemindOut:
        check_id(thread_id, "conversation")
        account, thread = await self._search.get_thread(user_id, thread_id, account_hint)
        last = thread.messages[-1]
        item = await self._actions.follow_up_item(user_id, connection_id=account.connection_id, account=account.email, thread_id=thread.id, message_id=last.id,
                                                  subject=last.subject or thread.messages[0].subject or "this conversation")
        if item["status"] != "open":
            conv = item.get("converted_to") or {}
            return x.RemindOut(item_id=str(item["_id"]), reminder_id=conv.get("id"), already_existed=True, note="A follow-up reminder for this conversation already exists. No second one was created.")
        try:
            done, reminder = await self._actions.to_reminder(user_id, str(item["_id"]), remind_at=remind_at)
        except EmailStateError:  # a concurrent request converted it first
            fresh = await self._actions.get(user_id, str(item["_id"]))
            return x.RemindOut(item_id=str(item["_id"]), reminder_id=(fresh.get("converted_to") or {}).get("id"), already_existed=True,
                               note="A follow-up reminder for this conversation already exists. No second one was created.")
        return x.RemindOut(item_id=str(item["_id"]), reminder_id=str(reminder.id), already_existed=False, note="Follow-up reminder created in your Planner, linked to this conversation.")


class MailInsights:
    def __init__(self, settings: Settings, search: SearchService, cache: OwnedRepository, drafts: OwnedRepository, items: OwnedRepository) -> None:
        self._s = settings
        self._search = search
        self._cache = cache
        self._drafts = drafts
        self._items = items

    async def overview(self, user_id: ObjectId, *, days: int, account_hint: str | None = None) -> x.InsightsOut:
        now = utcnow()
        after = (now.date() - timedelta(days=days)).isoformat()
        account, msgs, more = await self._search.collect(user_id, SearchQuery(folder="inbox", after=after, page_size=50), max_items=100, account_hint=account_hint)
        _, att_page = await self._search.search(user_id, SearchQuery(folder="inbox", after=after, has_attachment=True, page_size=1), str(account.connection_id))
        senders: Counter[str] = Counter()
        names: dict[str, str | None] = {}
        weekday: Counter[str] = Counter()
        per_day: Counter[str] = Counter()
        for m in msgs:
            if m.sender:
                senders[m.sender.email] += 1
                names.setdefault(m.sender.email, m.sender.name)
            if m.date:
                weekday[WEEKDAYS[m.date.weekday()]] += 1
                per_day[m.date.date().isoformat()] += 1
        ids = {m.id for m in msgs}
        cached = [c for c in await self._cache.list(user_id, {"kind": "classification", "connection_id": ObjectId(account.connection_id), "thread_id": {"$in": [m.thread_id for m in msgs]}}, limit=500)
                  if c["version"].split(":")[0] in ids]
        drafts = Counter(d["status"] for d in await self._drafts.list(user_id, {"created_at": {"$gte": now - timedelta(days=days)}}, limit=500))
        actions = Counter(a["status"] for a in await self._items.list(user_id, {"created_at": {"$gte": now - timedelta(days=days)}}, limit=500))
        return x.InsightsOut(
            account=account.email, days=days, scanned=len(msgs), more_exist=more, unread=sum(1 for m in msgs if m.unread), with_attachments_estimate=att_page.estimated_total,
            top_senders=[x.SenderStat(email=e, name=names.get(e), messages=n) for e, n in senders.most_common(5)], by_weekday={d: weekday.get(d, 0) for d in WEEKDAYS},
            by_day=[{"date": d, "count": n} for d, n in sorted(per_day.items())], classified=len(cached),
            by_category=dict(Counter(c["data"]["category"] for c in cached)), by_priority=dict(Counter(c["data"]["priority"] for c in cached)),
            drafts=dict(drafts), action_items=dict(actions))
