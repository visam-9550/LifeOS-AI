"""The user's email-importance settings, per connected account, and what has been LEARNED from their corrections.

Settings are the user's own words and are never changed by the app. Learning is derived from stored feedback events (counts per sender and per category),
is only applied when the user has not switched it off, never goes against an explicit setting, and every learned item can be listed, ignored or reset.
"""
from typing import Any

from bson import ObjectId

from app.mail import priority as rules
from app.mail.priority import has_content  # noqa: F401  (re-exported for the priority service)
from app.mail.providers.base import AccountRef
from app.repositories.owned import OwnedRepository
from app.schemas import mail_priority as p
from app.utils.time import utcnow

MAX_EVENTS = 500


def options_out() -> p.OptionsOut:
    return p.OptionsOut(categories=[p.OptionOut(key=k, label=v) for k, v in p.CATEGORY_OPTIONS], actions=[p.OptionOut(key=k, label=v) for k, v in p.ACTION_OPTIONS],
                        exclusions=[p.OptionOut(key=k, label=v) for k, v in p.EXCLUSION_OPTIONS], default_priority_notes=p.DEFAULT_PRIORITY_NOTES)


class PreferenceService:
    def __init__(self, prefs: OwnedRepository, feedback: OwnedRepository) -> None:
        self._prefs = prefs
        self._feedback = feedback

    async def load(self, user_id: ObjectId, connection_id: str) -> tuple[p.PreferencesIn, dict[str, Any]]:
        """(settings, stored record). A missing or unreadable record gives the defaults, so analysis always works."""
        doc = await self._prefs.find_one(user_id, {"connection_id": ObjectId(connection_id)}) or {}
        try:
            return p.PreferencesIn.model_validate(doc.get("prefs") or {}), doc
        except ValueError:
            return p.PreferencesIn(), doc

    async def save(self, user_id: ObjectId, account: AccountRef, data: p.PreferencesIn) -> dict[str, Any]:
        conn = ObjectId(account.connection_id)
        fields = {"prefs": data.model_dump(mode="json")}
        doc = await self._prefs.find_one(user_id, {"connection_id": conn})
        if doc is None:
            created = await self._prefs.insert(user_id, {"connection_id": conn, "version": 1, "learned_ignore": [], **fields})
            if created is not None:
                return created
            doc = await self._prefs.find_one(user_id, {"connection_id": conn})  # a concurrent save created it first
        assert doc is not None
        await self._prefs.set(user_id, doc["_id"], {**fields, "version": int(doc.get("version", 1)) + 1})  # a new version makes cached verdicts stale
        return await self._prefs.get(user_id, doc["_id"]) or doc

    async def learned(self, user_id: ObjectId, connection_id: str, prefs: p.PreferencesIn, doc: dict[str, Any]) -> list[dict[str, Any]]:
        events = await self._feedback.list(user_id, {"connection_id": ObjectId(connection_id)}, sort="_id", direction=1, limit=MAX_EVENTS)
        return rules.learned_items(rules.tally(events), prefs, set(doc.get("learned_ignore", [])))

    async def view(self, user_id: ObjectId, account: AccountRef) -> p.PreferencesOut:
        prefs, doc = await self.load(user_id, account.connection_id)
        learned = await self.learned(user_id, account.connection_id, prefs, doc)
        data = prefs.model_dump()
        return p.PreferencesOut(**data, account=account.email, configured=bool(doc) and has_content(prefs), version=int(doc.get("version", 0)), options=options_out(),
                                learned=[p.LearnedItemOut(**i) for i in learned], updated_at=doc.get("updated_at"))

    async def ignore_learned(self, user_id: ObjectId, connection_id: str, kind: str, key: str) -> None:
        doc = await self._prefs.find_one(user_id, {"connection_id": ObjectId(connection_id)})
        entry = f"{kind}:{key.lower()}"
        if doc is None:
            await self._prefs.insert(user_id, {"connection_id": ObjectId(connection_id), "version": 1, "prefs": p.PreferencesIn().model_dump(mode="json"), "learned_ignore": [entry]})
            return
        ignored = list(dict.fromkeys([*doc.get("learned_ignore", []), entry]))[:200]
        await self._prefs.set(user_id, doc["_id"], {"learned_ignore": ignored, "version": int(doc.get("version", 1)) + 1})

    async def reset_learned(self, user_id: ObjectId, connection_id: str) -> int:
        """Forget everything learned: the feedback events are deleted (the user's own settings are untouched)."""
        conn = ObjectId(connection_id)
        deleted = await self._feedback.delete_where(user_id, {"connection_id": conn})
        doc = await self._prefs.find_one(user_id, {"connection_id": conn})
        if doc is not None:
            await self._prefs.set(user_id, doc["_id"], {"learned_ignore": [], "version": int(doc.get("version", 1)) + 1})
        return deleted

    async def record(self, user_id: ObjectId, connection_id: str, event: dict[str, Any], retention_days: int) -> None:
        from datetime import timedelta
        await self._feedback.insert(user_id, {"connection_id": ObjectId(connection_id), **event, "expires_at": utcnow() + timedelta(days=retention_days)})
