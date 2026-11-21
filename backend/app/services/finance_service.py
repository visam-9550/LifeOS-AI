"""Finance business logic. Exact Decimal arithmetic; currencies are kept separate and never converted."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from bson import ObjectId

from app.core.errors import PossibleDuplicateError, RecordNotFoundError, ToolValidationError
from app.core.logging import audit
from app.models.finance import Budget, SavingsGoal, Transaction
from app.services.categorization_service import CategorizationService
from app.repositories.finance_repository import BudgetRepository, SavingsGoalRepository, TransactionRepository
from app.schemas import finance as f
from app.services.refs import choose_one, is_object_id
from app.utils.finance_text import description_key, token_overlap
from app.utils.money import fmt
from app.utils.recurrence import get_zone
from app.utils.time import utcnow

OVERALL = "overall"


def local_today(tz: str) -> date:
    return utcnow().astimezone(get_zone(tz)).date()


def period_bounds(period: str, today: date) -> tuple[date, date]:
    """Inclusive local-date range of the period containing `today`."""
    if period == "daily":
        return today, today
    if period == "weekly":
        start = today - timedelta(days=today.weekday())
        return start, start + timedelta(days=6)
    first = today.replace(day=1)
    next_month = (first + timedelta(days=32)).replace(day=1)
    return first, next_month - timedelta(days=1)


def previous_bounds(period: str, start: date) -> tuple[date, date]:
    return period_bounds(period, start - timedelta(days=1))


def _date_of(value: str | None, tz: str) -> str:
    """Local calendar date as ISO. Only the date part of a given value is used."""
    return value.strip()[:10] if value else local_today(tz).isoformat()


class FinanceService:
    def __init__(self, transactions: TransactionRepository, budgets: BudgetRepository,
                 goals: SavingsGoalRepository, categorization: CategorizationService) -> None:
        self._tx = transactions
        self._budgets = budgets
        self._goals = goals
        self._cat = categorization

    async def _slug(self, user_id: ObjectId, text: str) -> str:
        """Canonical category slug for what the user typed (their own unrecognised words are kept as typed)."""
        if " ".join(text.lower().split()) == OVERALL:
            return OVERALL
        return (await self._cat.resolve(user_id, text))[0]

    # ------------------------------------------------------------------ transactions
    async def record(self, user_id: ObjectId, tz: str, kind: str, data: f.TransactionIn, *,
                     source: dict[str, Any] | None = None) -> Transaction:
        """Persist exactly what the user stated. Nothing is inferred, estimated or converted.
        A transaction that looks like one already recorded is refused (PossibleDuplicateError) unless the caller sets
        `allow_duplicate`, so a retried or repeated message cannot silently double-count money."""
        occurred_on = _date_of(data.date, tz)
        description = " ".join(data.description.split()) if data.description else None
        key = description_key(description)
        if not data.allow_duplicate:
            duplicates = await self.find_duplicates(user_id, kind=kind, amount=data.amount, currency=data.currency,
                                                    occurred_on=occurred_on, key=key)
            if duplicates:
                first = duplicates[0]
                label = f" ('{first.description}')" if first.description else ""
                raise PossibleDuplicateError(
                    f"This looks like a transaction you already recorded: {fmt(first.amount, first.currency)} on "
                    f"{first.occurred_on}{label}. If it is a separate one, tell me and I will record it anyway.",
                    details=[{"id": str(d.id), "date": d.occurred_on, "amount": fmt(d.amount, d.currency),
                              "description": d.description or ""} for d in duplicates[:5]])
        choice = await self._cat.choose(user_id, kind=kind, category=data.category, subcategory=data.subcategory,
                                        description=description)
        created = await self._tx.create(user_id, {
            "type": kind, "amount": data.amount, "currency": data.currency, "category": choice.category,
            "subcategory": choice.subcategory, "category_source": choice.source, "category_confidence": choice.confidence,
            "category_recognized": choice.recognized, "description": description, "description_key": key,
            "notes": " ".join(data.notes.split()) if data.notes else None, "occurred_on": occurred_on, "timezone": tz,
            "status": data.status, "source": source or {"type": "manual"}})
        audit("finance_transaction_created", user_id=str(user_id), transaction_id=str(created.id),
              kind=kind, source=created.source.get("type"))  # ids only: amounts and descriptions are not logged
        return created

    async def find_duplicates(self, user_id: ObjectId, *, kind: str, amount: Decimal, currency: str, occurred_on: str,
                              key: str, exclude: ObjectId | None = None) -> list[Transaction]:
        """Existing transactions of the same type, currency and amount within one day whose description matches
        (same normalized key, or at least half the words in common, or neither has a description)."""
        day = date.fromisoformat(occurred_on)
        window = ((day - timedelta(days=1)).isoformat(), (day + timedelta(days=1)).isoformat())
        out = []
        for candidate in await self._tx.near(user_id, type=kind, currency=currency, start=window[0], end=window[1]):
            if candidate.id == exclude or candidate.amount != amount:
                continue
            if ((key and candidate.description_key == key) or token_overlap(key, candidate.description_key) >= 0.5
                    or (not key and not candidate.description_key)):
                out.append(candidate)
        return out

    async def update_transaction(self, user_id: ObjectId, tz: str, ref: str, patch: f.TransactionPatch) -> Transaction:
        return await self.update_transaction_by_id(user_id, tz, (await self._resolve(user_id, ref)).id, patch)

    async def update_transaction_by_id(self, user_id: ObjectId, tz: str, tx_id: ObjectId, patch: f.TransactionPatch) -> Transaction:
        current = await self._tx.get(user_id, tx_id)
        if current is None:
            raise RecordNotFoundError("I couldn't find that transaction.")
        changes: dict[str, Any] = {}
        if patch.amount is not None:
            changes["amount"] = patch.amount
        if patch.currency is not None and patch.currency != current.currency:
            if patch.amount is None:  # changing only the currency would silently re-label money, not convert it
                raise ToolValidationError("To change the currency, also give the amount in the new currency. I never convert currencies.")
            changes["currency"] = patch.currency
        if patch.description is not None:
            changes["description"] = " ".join(patch.description.split())
            changes["description_key"] = description_key(changes["description"])
        corrected: tuple[str, str | None] | None = None
        if patch.category is not None:
            slug, recognized = await self._cat.resolve(user_id, patch.category)
            sub = await self._cat.resolve_sub(user_id, slug, patch.subcategory)
            changes.update(category=slug, subcategory=sub, category_source="user", category_confidence=1.0,
                           category_recognized=recognized)
            if slug != current.category or sub != current.subcategory:
                corrected = (slug, sub)
        elif patch.subcategory is not None:
            changes["subcategory"] = await self._cat.resolve_sub(user_id, current.category, patch.subcategory)
        if patch.notes is not None:
            changes["notes"] = " ".join(patch.notes.split())
        if patch.status is not None:
            changes["status"] = patch.status
        if patch.date is not None:
            changes["occurred_on"] = _date_of(patch.date, tz)
        updated = await self._tx.update(user_id, current, changes)
        if updated is None:
            raise RecordNotFoundError("I couldn't find that transaction.")
        audit("finance_transaction_updated", user_id=str(user_id), transaction_id=str(tx_id), fields=sorted(changes))
        if corrected and updated.category_recognized:
            # An explicit correction teaches a rule for FUTURE transactions; past transactions are never rewritten.
            await self._cat.learn(user_id, updated.description_key, corrected[0], corrected[1])
        return updated

    async def delete_transaction(self, user_id: ObjectId, ref: str) -> Transaction:
        tx = await self._resolve(user_id, ref)
        await self.delete_transaction_by_id(user_id, tx.id)
        return tx

    async def delete_transaction_by_id(self, user_id: ObjectId, tx_id: ObjectId) -> bool:
        deleted = await self._tx.soft_delete(user_id, tx_id)
        if deleted:
            audit("finance_transaction_deleted", user_id=str(user_id), transaction_id=str(tx_id))
        return deleted

    async def get_transaction(self, user_id: ObjectId, tx_id: ObjectId) -> Transaction | None:
        return await self._tx.get(user_id, tx_id)

    async def list_transactions(self, user_id: ObjectId, data: f.TransactionListIn) -> tuple[list[Transaction], int, list[f.CurrencyTotals], bool]:
        """(page, total matches, per-currency totals over ALL matches, truncated). Filters beyond date/category/type are
        applied in Python Decimals so amount comparisons are exact."""
        rows, truncated = await self._tx.scan(
            user_id, type=data.type, category=await self._slug(user_id, data.category) if data.category else None,
            start=data.from_date[:10] if data.from_date else None, end=data.to_date[:10] if data.to_date else None,
            include_pending=data.status in (None, "pending"))
        needle = data.q.lower().strip() if data.q else None
        matches = [t for t in rows
                   if (data.min_amount is None or t.amount >= data.min_amount)
                   and (data.max_amount is None or t.amount <= data.max_amount)
                   and (data.status is None or t.status == data.status)
                   and (needle is None or needle in (t.description or "").lower() or needle in (t.notes or "").lower())]
        totals: dict[str, list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0)])
        for t in matches:
            if t.status == "posted":  # pending transactions are listed but never added to totals
                totals[t.currency][0 if t.type == "income" else 1] += t.amount
        return (matches[:data.limit], len(matches),
                [f.CurrencyTotals(currency=c, income=v[0], expense=v[1]) for c, v in sorted(totals.items())], truncated)

    # ------------------------------------------------------------------ budgets
    async def create_budget(self, user_id: ObjectId, data: f.BudgetIn) -> Budget:
        created = await self._budgets.create(user_id, {"category": await self._slug(user_id, data.category),
                                                       "currency": data.currency, "period": data.period, "amount": data.amount})
        if created is None:
            raise ToolValidationError(f"A {data.period} {data.currency} budget for '{data.category}' already exists. Update it instead.")
        return created

    async def update_budget(self, user_id: ObjectId, data: f.BudgetUpdateIn) -> Budget:
        found = await self._budgets.find(user_id, category=await self._slug(user_id, data.category), period=data.period, currency=data.currency)
        budget = choose_one(found, data.category, "budget", lambda b: f"{b.category} ({b.currency})")
        updated = await self._budgets.set_amount(user_id, budget.id, data.amount)
        assert updated is not None
        return updated

    async def budget_status(self, user_id: ObjectId, tz: str, data: f.BudgetStatusIn) -> list[f.BudgetStatusItem]:
        budgets = await self._budgets.find(user_id, category=await self._slug(user_id, data.category) if data.category else None,
                                           period=data.period)
        start, end = period_bounds("weekly" if data.period == "weekly" else "monthly", local_today(tz))
        out = []
        for b in budgets:
            spent_rows = await self._tx.all_in_range(user_id, type="expense", category=None if b.category == OVERALL else b.category,
                                                     start=start.isoformat(), end=end.isoformat(), currency=b.currency)
            spent = sum((t.amount for t in spent_rows), Decimal(0))
            out.append(f.BudgetStatusItem(
                budget=f.BudgetItem.from_model(b), spent=spent, remaining=b.amount - spent,
                percent_used=int(spent / b.amount * 100), over_budget=spent > b.amount,
                period_start=start.isoformat(), period_end=end.isoformat()))
        return out

    async def list_budgets(self, user_id: ObjectId) -> list[Budget]:
        return await self._budgets.find(user_id, category=None, period=None)

    # ------------------------------------------------------------------ reports
    async def report(self, user_id: ObjectId, tz: str, data: f.ReportIn) -> f.ReportOut:
        today = local_today(tz)
        start, end = period_bounds(data.period, today)
        pstart, pend = previous_bounds(data.period, start)
        category = await self._slug(user_id, data.category) if data.category else None
        rows = await self._tx.all_in_range(user_id, category=category, start=start.isoformat(), end=end.isoformat(),
                                           currency=data.currency)
        before = await self._tx.all_in_range(user_id, type="expense", category=category, start=pstart.isoformat(),
                                             end=pend.isoformat(), currency=data.currency)
        prev: dict[str, Decimal] = defaultdict(Decimal)
        for t in before:
            prev[t.currency] += t.amount
        per: dict[str, dict[str, Any]] = defaultdict(lambda: {"income": Decimal(0), "expense": Decimal(0), "cats": defaultdict(Decimal)})
        for t in rows:
            bucket = per[t.currency]
            bucket["income" if t.type == "income" else "expense"] += t.amount
            if t.type == "expense":
                bucket["cats"][t.category] += t.amount
        reports = []
        for currency in sorted(set(per) | set(prev)):
            b = per.get(currency) or {"income": Decimal(0), "expense": Decimal(0), "cats": {}}
            spent, earlier = b["expense"], prev.get(currency, Decimal(0))
            shares = [f.CategoryShare(category=c, amount=a, percent=int(a / spent * 100) if spent else 0)
                      for c, a in sorted(b["cats"].items(), key=lambda kv: (-kv[1], kv[0]))]
            reports.append(f.CurrencyReport(
                currency=currency, income=b["income"], expense=spent, net=b["income"] - spent, by_category=shares,
                previous_expense=earlier,
                change_percent=int((spent - earlier) / earlier * 100) if earlier else None))
        return f.ReportOut(period=data.period, start=start.isoformat(), end=end.isoformat(), currencies=reports)

    # ------------------------------------------------------------------ savings goals
    async def create_savings_goal(self, user_id: ObjectId, data: f.SavingsGoalIn) -> SavingsGoal:
        return await self._goals.create(user_id, {
            "name": data.name, "currency": data.currency, "target_amount": data.target_amount,
            "saved_amount": data.saved_amount, "target_date": data.target_date[:10] if data.target_date else None})

    async def list_savings_goals(self, user_id: ObjectId) -> list[SavingsGoal]:
        return await self._goals.all_for_user(user_id)

    # ------------------------------------------------------------------ internals
    async def _resolve(self, user_id: ObjectId, ref: str) -> Transaction:
        if is_object_id(ref):
            found = await self._tx.get(user_id, ObjectId(ref.strip()))
            return choose_one([found] if found else [], ref, "transaction", self._label)
        return choose_one(await self._tx.find_by_text(user_id, ref), ref, "transaction", self._label)

    @staticmethod
    def _label(t: Transaction) -> str:
        return t.description or f"{t.category} {t.amount} {t.currency} on {t.occurred_on}"
