"""Minimal in-memory stand-in for the PyMongo async collections used by the repositories.

Supports exactly what the app uses: equality / $gt $gte $lt $lte $ne $in $regex filters, $set updates
(with dotted paths), sort/skip/limit cursors, unique constraints and fault injection. When
TEST_MONGODB_URL is set the same test-suite runs against a real MongoDB instead (see conftest).
"""
import copy
import re
from typing import Any

from bson import ObjectId
from pymongo.errors import ConnectionFailure, DuplicateKeyError

# collection name -> unique key tuples (partial: skipped when a field is absent/None)
UNIQUE = {"notifications": [("user_id", "dedupe_key")], "email_connections": [("user_id", "provider", "email")], "email_credentials": [("user_id", "connection_id")], "email_oauth_states": [("state_hash",)], "email_thread_summaries": [("user_id", "connection_id", "thread_id", "version")], "email_action_items": [("user_id", "dedupe_key")], "email_preferences": [("user_id", "connection_id")], "email_priority_results": [("user_id", "connection_id", "message_id")], "learning_roadmaps": [("user_id", "goal_id", "version")], "learning_lessons": [("user_id", "roadmap_id", "lesson_id")], "career_profiles": [("user_id",)], "learning_documents": [("user_id", "sha256")], "learning_profiles": [("user_id",)], "financial_insights": [("user_id", "key")], "statement_import_jobs": [("user_id", "statement_id")], "financial_categories": [("user_id", "slug")], "category_rules": [("user_id", "pattern_key")], "budgets": [("user_id", "category", "currency", "period")], "financial_transactions": [("user_id", "import_key")], "users": [("email",)], "sessions": [("token_hash",)], "messages": [("conversation_id", "client_request_id")],
          "execution_plans": [("user_id", "user_message_id")], "executions": [("user_id", "user_message_id")],
          "tool_execution_logs": [("user_id", "execution_id", "step_id")],
          "pending_confirmations": [("user_id", "execution_id")], "research_reports": [("user_id", "idempotency_key")], "day_plans": [("user_id", "date")]}


def _get(doc: dict, path: str) -> Any:
    cur: Any = doc
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _match_value(value: Any, cond: Any) -> bool:
    if isinstance(cond, dict) and any(k.startswith("$") for k in cond):
        for op, arg in cond.items():
            if op == "$gt" and not (value is not None and value > arg): return False
            if op == "$gte" and not (value is not None and value >= arg): return False
            if op == "$lt" and not (value is not None and value < arg): return False
            if op == "$lte" and not (value is not None and value <= arg): return False
            if op == "$ne" and value == arg: return False
            if op == "$in" and value not in arg: return False
            if op == "$nin" and value in arg: return False
            if op == "$regex":
                flags = re.I if "i" in cond.get("$options", "") else 0
                if value is None or not re.search(arg, str(value), flags): return False
        return True
    return value == cond


def _matches(doc: dict, flt: dict) -> bool:
    return all(any(_matches(doc, f) for f in v) if k == "$or" else _match_value(_get(doc, k), v) for k, v in flt.items())


class _Result:
    def __init__(self, **kw): self.__dict__.update(kw)


class _Cursor:
    def __init__(self, docs: list[dict]): self._docs = docs
    def sort(self, key, direction=1):
        self._docs.sort(key=lambda d: (_get(d, key) is None, _get(d, key)), reverse=direction < 0); return self
    def skip(self, n): self._docs = self._docs[n:]; return self
    def limit(self, n): self._docs = self._docs[:n] if n else self._docs; return self
    async def to_list(self, length=None): return [copy.deepcopy(d) for d in (self._docs[:length] if length else self._docs)]


class FakeCollection:
    def __init__(self, name: str, db: "FakeDatabase"):
        self.name, self._db, self.docs = name, db, []

    def _check(self):
        if self._db.fail:
            raise ConnectionFailure("simulated MongoDB outage")

    async def create_index(self, *a, **k): return "idx"

    async def insert_one(self, doc: dict):
        self._check()
        doc = copy.deepcopy(doc)
        doc.setdefault("_id", ObjectId())
        for keys in UNIQUE.get(self.name, []):
            vals = [_get(doc, k) for k in keys]
            if any(v is None for v in vals):
                continue
            if any(all(_get(e, k) == v for k, v in zip(keys, vals)) for e in self.docs):
                raise DuplicateKeyError(f"duplicate key {keys}")
        self.docs.append(doc)
        return _Result(inserted_id=doc["_id"])

    async def find_one(self, flt: dict):
        self._check()
        return next((copy.deepcopy(d) for d in self.docs if _matches(d, flt)), None)

    def find(self, flt: dict | None = None):
        self._check()
        return _Cursor([d for d in self.docs if _matches(d, flt or {})])

    async def count_documents(self, flt: dict):
        self._check()
        return sum(1 for d in self.docs if _matches(d, flt))

    @staticmethod
    def _apply(d: dict, update: dict) -> None:
        def container(path: str):
            parts, cur = path.split("."), d
            for p in parts[:-1]:
                cur = cur.setdefault(p, {})
            return cur, parts[-1]
        for path, value in update.get("$set", {}).items():
            cur, key = container(path)
            cur[key] = value
        for path, value in update.get("$inc", {}).items():
            cur, key = container(path)
            cur[key] = (cur.get(key) or 0) + value
        for path, value in update.get("$push", {}).items():
            cur, key = container(path)
            cur.setdefault(key, []).append(copy.deepcopy(value))
        for path in update.get("$unset", {}):
            cur, key = container(path)
            cur.pop(key, None)

    async def update_one(self, flt: dict, update: dict):
        self._check()
        for d in self.docs:
            if _matches(d, flt):
                self._apply(d, update)
                return _Result(matched_count=1, modified_count=1)
        return _Result(matched_count=0, modified_count=0)

    async def update_many(self, flt: dict, update: dict):
        self._check()
        n = 0
        for d in self.docs:
            if _matches(d, flt):
                self._apply(d, update)
                n += 1
        return _Result(matched_count=n, modified_count=n)

    async def delete_one(self, flt: dict):
        self._check()
        for i, d in enumerate(self.docs):
            if _matches(d, flt):
                del self.docs[i]
                return _Result(deleted_count=1)
        return _Result(deleted_count=0)

    async def delete_many(self, flt: dict):
        self._check()
        keep = [d for d in self.docs if not _matches(d, flt)]
        n, self.docs = len(self.docs) - len(keep), keep
        return _Result(deleted_count=n)


class FakeDatabase:
    """Duck-types app.core.database.Database."""

    def __init__(self):
        self.fail = False  # flip to simulate a MongoDB outage
        for name in ("users", "conversations", "messages", "sessions", "execution_failures", "execution_plans",
                     "executions", "tool_execution_logs", "pending_confirmations", "tasks", "reminders", "notifications",
                     "financial_transactions", "budgets", "savings_goals", "financial_categories", "category_rules",
                     "financial_statements", "statement_import_jobs", "financial_insights", "learning_goals", "learning_progress",
                     "learning_profiles", "email_connections", "email_credentials", "email_oauth_states", "email_drafts", "email_thread_summaries", "email_action_items", "email_execution_logs", "email_preferences", "email_priority_results", "email_priority_feedback", "skill_assessments", "skill_assessment_results", "learning_roadmaps", "learning_lessons", "learning_projects", "coding_submissions", "interview_sessions", "career_profiles", "learning_documents", "learning_chunks", "tutor_sessions", "memories", "research_reports", "day_plans", "shopping_items"):
            setattr(self, name, FakeCollection(name, self))

    async def ping(self):
        if self.fail:
            raise ConnectionFailure("simulated MongoDB outage")

    async def ensure_indexes(self): return None
    async def close(self): return None
