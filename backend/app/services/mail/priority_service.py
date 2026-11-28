"""Personalised important-email analysis, the dashboard's data and the user's feedback.

Pipeline (the email-intelligence workflow): load the user's settings -> bounded scan of recent inbox mail (or the messages asked for) -> reuse stored verdicts that are still
valid -> the model drafts a verdict for the rest, shown the settings and fixed hints -> the backend rules decide the final result -> store it (never the email body) -> return.
The model never touches the mailbox, and no code path here can change it: the provider contract has no archive, delete, label or send method that this service uses.
"""
import asyncio
from datetime import timedelta
from typing import Any

from bson import ObjectId
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.config import Settings
from app.core.errors import RecordNotFoundError, ToolValidationError
from app.core.tracing import private_trace
from app.mail import priority as rules
from app.mail import safety
from app.mail.providers.base import AccountRef, Message, SearchQuery
from app.mail.safety import email_block
from app.prompts.mail import PRIORITY_SYSTEM, PRIORITY_USER
from app.repositories.owned import OwnedRepository
from app.schemas import mail_priority as p
from app.services.llm_service import LLMProvider
from app.services.mail.audit_log import MailAudit
from app.services.mail.preference_service import PreferenceService, has_content
from app.services.mail.search_service import SearchService, check_id
from app.utils.time import utcnow

PROMPT_VERSION = "p6"  # bumped when the rating rules changed: older stored verdicts are re-rated
RESULT_DAYS = 90  # stored verdicts (metadata and short model text, never the email body) expire after this
FEEDBACK_DAYS = 365
EXCERPT = 1500
BATCH = 5  # small batches: asked for a long list, models often return only some of it
FETCH_CONCURRENCY = 6
LLM_CONCURRENCY = 3


def settings_text(prefs: p.PreferencesIn) -> str:
    labels = dict(p.CATEGORY_OPTIONS)
    actions = dict(p.ACTION_OPTIONS)
    excl = dict(p.EXCLUSION_OPTIONS)
    lines: list[str] = []
    cats = [labels[c] for c in prefs.categories] + prefs.custom_categories
    lines.append("Kinds of email that matter: " + ("; ".join(cats) if cats else "(not chosen: judge by general importance)"))
    if prefs.senders:
        lines.append("Important senders: " + "; ".join(f"{s.value} ({s.kind}, {s.role}{', VIP' if s.vip else ''})" for s in prefs.senders[:40]))
    if prefs.keywords:
        lines.append("Keywords and topics that signal importance: " + "; ".join(prefs.keywords[:40]))
    if prefs.action_types:
        lines.append("Kinds of action that need attention: " + "; ".join(actions[a] for a in prefs.action_types))
    ex = [excl[e] for e in prefs.exclusions] + prefs.custom_exclusions
    if ex:
        lines.append("Rank lower (but never ignore bank, invoice, security or official mail): " + "; ".join(ex))
    notes = {**p.DEFAULT_PRIORITY_NOTES, **prefs.priority_notes}
    lines.append("Priority levels in the owner's words: " + " | ".join(f"{k}: {notes[k]}" for k in p.PRIORITIES))
    return "\n".join(lines)


def hints_for(msg: Message, prefs: p.PreferencesIn) -> list[str]:
    rule, vip = rules.match_sender(prefs, msg.sender.email if msg.sender else None, msg.sender.name if msg.sender else None)
    out: list[str] = []
    if vip:
        out.append("the sender is one of the owner's VIP senders")
    elif rule is not None:
        out.append(f"the sender is one the owner listed as important ({rule.role})")
    hits = rules.keyword_hits(prefs, f"{msg.subject}\n{msg.body_text}")
    if hits:
        out.append("contains the owner's keyword(s): " + ", ".join(hits))
    if msg.list_unsubscribe:
        out.append("sent in bulk (it has an unsubscribe header): marketing, a newsletter or an automated notification, not a personal email")
    return out


class PriorityService:
    def __init__(self, settings: Settings, search: SearchService, prefs: PreferenceService, results: OwnedRepository, feedback: OwnedRepository, audit: MailAudit,
                 llm: LLMProvider) -> None:
        self._s = settings
        self._search = search
        self._prefs = prefs
        self._results = results
        self._feedback = feedback
        self._audit = audit
        self._llm = llm

    # ------------------------------------------------------------------ settings
    async def get_preferences(self, user_id: ObjectId, account_hint: str | None = None) -> p.PreferencesOut:
        account = await self._search._accounts.resolve(user_id, account_hint)
        return await self._prefs.view(user_id, account)

    async def save_preferences(self, user_id: ObjectId, data: p.PreferencesIn, account_hint: str | None = None) -> p.PreferencesOut:
        account = await self._search._accounts.resolve(user_id, account_hint)
        await self._prefs.save(user_id, account, data)
        return await self._prefs.view(user_id, account)

    async def forget_learned(self, user_id: ObjectId, account_hint: str | None = None, *, kind: str | None = None, key: str | None = None) -> p.PreferencesOut:
        account = await self._search._accounts.resolve(user_id, account_hint)
        if kind and key:
            if kind not in ("sender", "category"):
                raise ToolValidationError("Unknown kind of learned item.")
            await self._prefs.ignore_learned(user_id, account.connection_id, kind, key)
        else:
            await self._prefs.reset_learned(user_id, account.connection_id)
        return await self._prefs.view(user_id, account)

    # ------------------------------------------------------------------ views
    @staticmethod
    def _out(doc: dict[str, Any]) -> p.PriorityResultOut:
        d, ov = doc["data"], doc.get("override") or {}
        priority = ov.get("priority") or d["priority"]
        important = ov["is_important"] if ov.get("is_important") is not None else d["is_important"]
        return p.PriorityResultOut(
            email_id=doc["message_id"], thread_id=doc["thread_id"], subject=doc.get("subject", ""), sender_name=doc.get("sender_name"), sender_email=doc.get("sender_email"),
            received_at=doc.get("received_at"), has_attachments=doc.get("has_attachments", False), is_important=bool(important), priority=priority,
            category=ov.get("category") or d["category"], sender_importance=d["sender_importance"], requires_action=d["requires_action"], action_type=d["action_type"],
            deadline=d.get("deadline"), summary=d.get("summary", ""), importance_reason=d.get("importance_reason", ""), recommended_action=d.get("recommended_action", ""),
            confidence=d.get("confidence", 0.0), mail_type=d.get("mail_type", "personal"), matches_preferences=bool(d.get("matches_preferences")), signals=d.get("signals", []), suspicious=doc.get("suspicious", False), user_corrected=bool(ov), dismissed=bool(doc.get("dismissed")),
            analyzed_at=doc.get("updated_at"))

    @staticmethod
    def _counts(items: list[p.PriorityResultOut], configured: bool) -> p.PriorityCounts:
        """What the dashboard headlines. Once the user has set preferences, only mail that matches them is counted as important."""
        live = [i for i in items if not i.dismissed and (i.matches_preferences or not configured)]
        c = p.PriorityCounts()
        for i in live:
            setattr(c, i.priority, getattr(c, i.priority) + 1)
        c.needs_reply = sum(1 for i in live if i.requires_action and i.action_type == "reply")
        c.needs_action = sum(1 for i in live if i.requires_action)
        c.has_deadline = sum(1 for i in live if i.deadline)
        c.vip_senders = sum(1 for i in live if i.sender_importance == "vip")
        return c

    @staticmethod
    def _sort(items: list[p.PriorityResultOut]) -> list[p.PriorityResultOut]:
        order = {name: i for i, name in enumerate(reversed(rules.LEVELS))}  # critical first
        return sorted(items, key=lambda i: (order[i.priority], -(i.received_at.timestamp() if i.received_at else 0)))

    async def results(self, user_id: ObjectId, account_hint: str | None = None, *, days: int = 14, include_dismissed: bool = False) -> p.PriorityListOut:
        account = await self._search._accounts.resolve(user_id, account_hint)
        prefs, doc = await self._prefs.load(user_id, account.connection_id)
        since = utcnow() - timedelta(days=days)
        docs = await self._results.list(user_id, {"connection_id": ObjectId(account.connection_id), "received_at": {"$gte": since}}, sort="received_at", direction=-1, limit=200)
        configured = bool(doc) and has_content(prefs)
        version = int(doc.get("version", 0))
        fresh = [d for d in docs if self._fresh(d, version)]
        stale = len(docs) - len(fresh)
        items = [self._out(d) for d in fresh]
        if not include_dismissed:
            items = [i for i in items if not i.dismissed]
        return p.PriorityListOut(account=account.email, items=self._sort(items), counts=self._counts(items, configured), configured=configured, stale=stale)

    # ------------------------------------------------------------------ analysis
    async def analyze(self, user_id: ObjectId, data: p.AnalyzeIn) -> p.PriorityListOut:
        account = await self._search._accounts.resolve(user_id, data.account_id)
        conn = ObjectId(account.connection_id)
        prefs, doc = await self._prefs.load(user_id, account.connection_id)
        version = int(doc.get("version", 0))
        more = False
        if data.message_ids:
            ids = list(dict.fromkeys(check_id(i, "message") for i in data.message_ids))[:20]
        else:
            after = (utcnow().date() - timedelta(days=data.days)).isoformat()
            _, summaries, more = await self._search.collect(user_id, SearchQuery(folder="inbox", after=after, page_size=30), max_items=data.limit, account_hint=account.connection_id)
            ids = [s.id for s in summaries]
        stored = {d["message_id"]: d for d in await self._results.list(user_id, {"connection_id": conn, "message_id": {"$in": ids}}, limit=len(ids) or 1)} if ids else {}
        todo = [i for i in ids if data.refresh or not self._fresh(stored.get(i), version)]
        if todo:
            messages = await self._search.get_messages(user_id, account, todo, concurrency=FETCH_CONCURRENCY)
            learned = await self._prefs.learned(user_id, account.connection_id, prefs, doc)
            await self._judge(user_id, account, messages, prefs, version, learned, stored)
            stored = {d["message_id"]: d for d in await self._results.list(user_id, {"connection_id": conn, "message_id": {"$in": ids}}, limit=len(ids))}
        configured = bool(doc) and has_content(prefs)
        # only verdicts made under the CURRENT preferences: an email the model skipped keeps no old verdict on screen
        items = [self._out(stored[i]) for i in ids if i in stored and self._fresh(stored[i], version)]
        unrated = sum(1 for i in ids if i in stored and not self._fresh(stored[i], version))
        return p.PriorityListOut(account=account.email, items=self._sort(items), counts=self._counts(items, configured), scanned=len(ids), more_exist=more, configured=configured,
                                 stale=unrated)

    @staticmethod
    def _fresh(doc: dict[str, Any] | None, version: int) -> bool:
        return bool(doc) and doc.get("prefs_version") == version and doc.get("prompt_version") == PROMPT_VERSION

    async def _judge(self, user_id: ObjectId, account: AccountRef, messages: list[Message], prefs: p.PreferencesIn, version: int, learned: list[dict[str, Any]],
                     stored: dict[str, dict[str, Any]]) -> None:
        system = PRIORITY_SYSTEM.format(action_types=", ".join(p.ACTION_TYPES), categories=", ".join(sorted(rules.topic_categories(prefs))))
        settings = settings_text(prefs)
        gate = asyncio.Semaphore(LLM_CONCURRENCY)

        async def ask(batch: list[Message]) -> dict[str, p.PriorityItemDraft]:
            blocks = "\n\n".join(email_block(m, i, EXCERPT) + "\n<hints>" + "; ".join(hints_for(m, prefs) or ["none"]) + "</hints>" for i, m in enumerate(batch, start=1))
            prompt = PRIORITY_USER.format(owner=account.email, today=utcnow().date().isoformat(), settings=settings, emails=blocks, count=len(batch))
            async with gate:
                async with self._audit.track(user_id, "analyze_priority", account) as info:
                    with private_trace():
                        draft = await self._llm.structured(p.PriorityDraft, [SystemMessage(content=system), HumanMessage(content=prompt)])
                    info["count"] = len(batch)
            ids = {m.id for m in batch}
            found: dict[str, p.PriorityItemDraft] = {}
            for item in draft.items:  # by id, or by the email's number when a long provider id was copied wrongly
                if item.message_id in ids:
                    found.setdefault(item.message_id, item)
                elif item.n is not None and 1 <= item.n <= len(batch):
                    found.setdefault(batch[item.n - 1].id, item)
            return found

        async def rate(batch: list[Message]) -> dict[str, p.PriorityItemDraft]:
            found = await ask(batch)
            missing = [m for m in batch if m.id not in found]
            if missing and len(batch) > 1:  # the model left some out: ask about each of those on its own, so no email keeps an old or no verdict
                for extra in await asyncio.gather(*(ask([m]) for m in missing)):
                    found.update(extra)
            return found

        batches = [messages[i:i + BATCH] for i in range(0, len(messages), BATCH)]
        by_id: dict[str, p.PriorityItemDraft] = {}
        for found in await asyncio.gather(*(rate(b) for b in batches)):
            by_id.update(found)
        now = utcnow()
        for m in messages:
            item = by_id.get(m.id)
            if item is None:
                continue  # the model skipped it: it is simply not rated (never guessed)
            verdict = rules.decide(item, subject=m.subject, body=m.body_text, sender_email=m.sender.email if m.sender else None,
                                   sender_name=m.sender.name if m.sender else None, prefs=prefs, learned=learned, bulk=m.list_unsubscribe, labels=tuple(m.labels))
            fields = {"thread_id": m.thread_id, "prefs_version": version, "prompt_version": PROMPT_VERSION, "data": verdict, "subject": m.subject[:300],
                      "sender_name": m.sender.name if m.sender else None, "sender_email": m.sender.email if m.sender else None, "received_at": m.date,
                      "has_attachments": m.has_attachments, "suspicious": bool(safety.suspicion_signals(m)), "expires_at": now + timedelta(days=RESULT_DAYS)}
            existing = stored.get(m.id)
            if existing:
                await self._results.set(user_id, existing["_id"], fields)  # the user's own correction (override, dismissed) is kept
            else:
                await self._results.insert(user_id, {"connection_id": ObjectId(account.connection_id), "message_id": m.id, "override": None, "dismissed": False, **fields})

    # ------------------------------------------------------------------ feedback
    async def feedback(self, user_id: ObjectId, data: p.FeedbackIn) -> p.FeedbackOut:
        account = await self._search._accounts.resolve(user_id, data.account_id)
        conn = ObjectId(account.connection_id)
        check_id(data.message_id, "message")
        doc = await self._results.find_one(user_id, {"connection_id": conn, "message_id": data.message_id})
        if doc is None:
            raise RecordNotFoundError("That email has not been analysed yet, so there is nothing to correct.")
        prefs, pdoc = await self._prefs.load(user_id, account.connection_id)
        current = self._out(doc)
        override = dict(doc.get("override") or {})
        fields: dict[str, Any] = {}
        a = data.action
        if a == "mark_important":
            override.update({"is_important": True, "priority": current.priority if rules.RANK[current.priority] >= rules.RANK["high"] else "high"})
        elif a == "mark_not_important":
            override.update({"is_important": False, "priority": "low"})
        elif a == "change_priority":
            if data.priority is None:
                raise ToolValidationError("Choose a priority.")
            override.update({"priority": data.priority, "is_important": data.priority in ("critical", "high")})
        elif a == "correct_category":
            valid = rules.allowed_categories(prefs)
            if not data.category or data.category not in valid:
                raise ToolValidationError("Choose one of your categories.")
            override["category"] = data.category
        elif a == "dismiss":
            fields["dismissed"] = True
        elif a == "restore":
            override, fields["dismissed"] = {}, False
        fields["override"] = override or None
        await self._results.set(user_id, doc["_id"], fields)
        await self._prefs.record(user_id, account.connection_id, {"message_id": data.message_id, "thread_id": doc["thread_id"], "sender_email": (doc.get("sender_email") or "").lower(),
                                                                  "category": current.category, "action": a, "priority": data.priority or override.get("priority")}, FEEDBACK_DAYS)
        fresh = await self._results.get(user_id, doc["_id"]) or doc
        learned = await self._prefs.learned(user_id, account.connection_id, prefs, pdoc)
        return p.FeedbackOut(result=self._out(fresh), learned=[p.LearnedItemOut(**i) for i in learned])
