"""Budgets: limits per category/subcategory (or overall), thresholds, status, and period-over-period history.

A budget repeats every period (week or month), so there is no renewal step: `active` switches it on or off. All arithmetic is
exact Decimal. 'No qualifying transactions' is reported separately from 'spent nothing' (`transactions_counted`).
"""
from decimal import Decimal
from typing import Literal

from bson import ObjectId

from app.core.errors import RecordNotFoundError, ToolValidationError
from app.core.logging import audit
from app.models.finance import Budget, Transaction
from app.repositories.finance_repository import BudgetRepository, TransactionRepository
from app.schemas import finance as f
from app.services.categorization_service import CategorizationService
from app.services.refs import choose_one
from app.utils.money import fmt
from app.utils.periods import last_periods, local_today, period_bounds

OVERALL = "overall"
Scope = Literal["overall", "category", "subcategory"]


def _percent(spent: Decimal, limit: Decimal) -> int:
    return int(spent / limit * 100)


class BudgetService:
    def __init__(self, budgets: BudgetRepository, transactions: TransactionRepository, categorization: CategorizationService) -> None:
        self._budgets = budgets
        self._tx = transactions
        self._cat = categorization

    # ------------------------------------------------------------------ resolving what the budget covers
    async def _scope(self, user_id: ObjectId, text: str) -> tuple[str, Scope]:
        if " ".join(text.lower().split()) == OVERALL:
            return OVERALL, "overall"
        slug, recognized = await self._cat.resolve(user_id, text)
        if recognized:
            return slug, "category"
        found = await self._cat.find_subcategory(user_id, text)
        return (found[1], "subcategory") if found else (slug, "category")

    async def _scope_of(self, user_id: ObjectId, budget: Budget) -> Scope:
        if budget.category == OVERALL:
            return "overall"
        slug, scope = await self._scope(user_id, budget.category)
        return scope

    # ------------------------------------------------------------------ create / update
    async def _known_category(self, user_id: ObjectId, text: str) -> None:
        """A budget only counts spending in its own category, so a word no transaction can ever have ('food') would silently track nothing.
        Refuse it and offer the categories that do exist and look related; the user's own free-text categories that have spending are fine."""
        from app.core.errors import AmbiguousCategoryError
        from app.services.finance_taxonomy import SYSTEM_CATEGORIES
        if " ".join(text.lower().split()) == OVERALL:
            return
        slug, recognized = await self._cat.resolve(user_id, text)
        if recognized or await self._cat.find_subcategory(user_id, text):
            return
        if await self._tx.count_using_category(user_id, slug):
            return
        word = text.lower()
        related = [c.slug for c in SYSTEM_CATEGORIES if c.kind != "income" and (
            word in c.name.lower() or any(word in a for a in c.synonyms) or any(word in n.lower() for _, n in c.subcategories))]
        options = related or [c.slug for c in SYSTEM_CATEGORIES if c.kind != "income"]
        raise AmbiguousCategoryError(f"There's no '{text}' category, so that budget would never count any spending. Which category should it "
                                     f"track? Options include: {', '.join(options[:8])}")

    async def create(self, user_id: ObjectId, tz: str, data: f.BudgetIn) -> Budget:
        await self._known_category(user_id, data.category)
        slug, _ = await self._scope(user_id, data.category)
        start, _ = period_bounds(data.period if data.period == "weekly" else "monthly", local_today(tz))
        created = await self._budgets.create(user_id, {
            "category": slug, "currency": data.currency, "period": data.period, "amount": data.amount,
            "alert_thresholds": data.alert_thresholds, "effective_from": start.isoformat()})
        if created is None:
            raise ToolValidationError(f"A {data.period} {data.currency} budget for '{slug}' already exists. "
                                      "Update it instead (it may be switched off: you can turn it back on).")
        audit("finance_budget_created", user_id=str(user_id), budget_id=str(created.id))
        return created

    async def update_by_ref(self, user_id: ObjectId, data: f.BudgetUpdateIn) -> Budget:
        slug, _ = await self._scope(user_id, data.category)
        found = await self._budgets.find(user_id, category=slug, period=data.period, currency=data.currency)
        budget = choose_one(found, data.category, "budget", lambda b: f"{b.category} ({b.currency})")
        return await self.update_by_id(user_id, budget.id, f.BudgetPatch(amount=data.amount, alert_thresholds=data.alert_thresholds,
                                                                         active=data.active))

    async def update_by_id(self, user_id: ObjectId, budget_id: ObjectId, patch: f.BudgetPatch) -> Budget:
        changes = {k: v for k, v in patch.model_dump(exclude_none=True).items()}
        updated = await self._budgets.patch(user_id, budget_id, changes)
        if updated is None:
            raise RecordNotFoundError("I couldn't find that budget.")
        audit("finance_budget_updated", user_id=str(user_id), budget_id=str(budget_id), fields=sorted(changes))
        return updated

    async def get(self, user_id: ObjectId, budget_id: ObjectId) -> Budget | None:
        return await self._budgets.get(user_id, budget_id)

    async def list_budgets(self, user_id: ObjectId) -> list[Budget]:
        return await self._budgets.find(user_id, category=None, period=None)

    # ------------------------------------------------------------------ spending against a budget
    async def _rows(self, user_id: ObjectId, budget: Budget, scope: Scope, start: str, end: str) -> tuple[list[Transaction], bool]:
        return await self._tx.scan(
            user_id, type="expense", currency=budget.currency, start=start, end=end,
            category=budget.category if scope == "category" else None,
            subcategory=budget.category if scope == "subcategory" else None)

    @staticmethod
    def _alerts(budget: Budget, spent: Decimal) -> tuple[str, list[int], list[str]]:
        crossed = [t for t in budget.alert_thresholds if spent * 100 >= budget.amount * t]
        label = f"{budget.category} {budget.period} budget"
        if spent > budget.amount:
            return "over", crossed, [f"Over budget: {fmt(spent, budget.currency)} spent against {fmt(budget.amount, budget.currency)} "
                                     f"(over by {fmt(spent - budget.amount, budget.currency)}) on the {label}."]
        if crossed:
            return "warning", crossed, [f"{max(crossed)}% of the {label} has been used "
                                        f"({fmt(spent, budget.currency)} of {fmt(budget.amount, budget.currency)})."]
        return "ok", crossed, []

    async def status(self, user_id: ObjectId, tz: str, data: f.BudgetStatusIn, *, include_inactive: bool = False) -> list[f.BudgetStatusItem]:
        slug = (await self._scope(user_id, data.category))[0] if data.category else None
        budgets = await self._budgets.find(user_id, category=slug, period=data.period, include_inactive=include_inactive)
        start, end = period_bounds("weekly" if data.period == "weekly" else "monthly", local_today(tz))
        out = []
        for b in budgets:
            rows, truncated = await self._rows(user_id, b, await self._scope_of(user_id, b), start.isoformat(), end.isoformat())
            spent = sum((t.amount for t in rows), Decimal(0))
            level, crossed, warnings = self._alerts(b, spent) if b.active else ("ok", [], [])
            out.append(f.BudgetStatusItem(
                budget=f.BudgetItem.from_model(b), spent=spent, remaining=b.amount - spent, percent_used=_percent(spent, b.amount),
                over_budget=spent > b.amount, alert_level=level, crossed_thresholds=crossed, warnings=warnings,
                transactions_counted=len(rows), truncated=truncated, period_start=start.isoformat(), period_end=end.isoformat()))
        return out

    async def history(self, user_id: ObjectId, tz: str, data: f.BudgetHistoryIn) -> f.BudgetHistoryOut:
        slug, _ = await self._scope(user_id, data.category)
        found = await self._budgets.find(user_id, category=slug, period=data.period, currency=data.currency)
        budget = choose_one(found, data.category, "budget", lambda b: f"{b.category} ({b.currency})")
        return await self.history_for(user_id, tz, budget, data.periods)

    async def history_for(self, user_id: ObjectId, tz: str, budget: Budget, periods: int) -> f.BudgetHistoryOut:
        kind = "weekly" if budget.period == "weekly" else "monthly"
        today = local_today(tz)
        windows = last_periods(kind, today, periods)
        rows, truncated = await self._rows(user_id, budget, await self._scope_of(user_id, budget),
                                           windows[0][0].isoformat(), windows[-1][1].isoformat())
        items: list[f.BudgetPeriodItem] = []
        previous: Decimal | None = None
        for start, end in windows:
            inside = [t for t in rows if start.isoformat() <= t.occurred_on <= end.isoformat()]
            spent = sum((t.amount for t in inside), Decimal(0))
            change = int((spent - previous) / previous * 100) if (previous and inside) else None  # no records = no evidence of a change
            items.append(f.BudgetPeriodItem(
                period_start=start.isoformat(), period_end=end.isoformat(), spent=spent, limit=budget.amount,
                percent_used=_percent(spent, budget.amount), over_budget=spent > budget.amount, transactions_counted=len(inside),
                in_progress=start <= today <= end, change_vs_previous_percent=change,
                before_budget=bool(budget.effective_from and end.isoformat() < budget.effective_from)))
            previous = spent
        return f.BudgetHistoryOut(budget=f.BudgetItem.from_model(budget), periods=items, truncated=truncated)
