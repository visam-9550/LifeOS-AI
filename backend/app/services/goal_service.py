"""Savings goals: target, saved so far, contributions, completion and a monthly-contribution estimate.

Everything here is bookkeeping. Recording a contribution never moves money, and no estimate is invented: 'on track' is only
stated when there is both a target date and a contribution history to compare against.
"""
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, ROUND_UP, Decimal
from typing import Any

from bson import ObjectId

from app.core.errors import ToolValidationError
from app.core.logging import audit
from app.models.finance import SavingsGoal
from app.repositories.finance_repository import SavingsGoalRepository
from app.schemas import finance as f
from app.services.refs import choose_one, is_object_id
from app.utils.periods import local_today
from app.utils.time import utcnow

CENT = Decimal("0.01")
DAYS_PER_MONTH = Decimal("30.4375")
RECENT_DAYS = 90


def saved_total(goal: SavingsGoal) -> Decimal:
    return goal.saved_amount + sum((Decimal(c["amount"]) for c in goal.contributions), Decimal(0))


def goal_view(goal: SavingsGoal, today: date) -> f.SavingsItem:
    saved = saved_total(goal)
    remaining = max(goal.target_amount - saved, Decimal(0))
    notes: list[str] = []
    days_left = overdue = monthly_needed = None
    if goal.status == "active" and goal.target_date:
        days_left = (date.fromisoformat(goal.target_date) - today).days
        overdue = days_left <= 0 and remaining > 0
        if remaining > 0 and days_left > 0:
            months = max(Decimal(days_left) / DAYS_PER_MONTH, Decimal(1))  # under a month left: all of it is due within the month
            monthly_needed = (remaining / months).quantize(CENT, ROUND_UP)
        elif overdue:
            notes.append("The target date has passed and the goal is not reached yet.")
    recent_average = on_track = None
    if goal.contributions:
        since = (today - timedelta(days=RECENT_DAYS)).isoformat()
        recent = sum((Decimal(c["amount"]) for c in goal.contributions if c["date"] >= since), Decimal(0))
        recent_average = (recent / 3).quantize(CENT, ROUND_HALF_UP)
        if monthly_needed is not None:
            on_track = recent_average >= monthly_needed
    elif goal.status == "active" and goal.target_date:
        notes.append("No contributions are recorded yet, so progress against the target date can't be judged.")
    if goal.status == "active" and not goal.target_date:
        notes.append("Add a target date to get a monthly contribution estimate.")
    return f.SavingsItem(
        id=str(goal.id), name=goal.name, currency=goal.currency, target=goal.target_amount, saved=saved, remaining=remaining,
        percent=int(min(saved * 100 / goal.target_amount, Decimal(100))), target_date=goal.target_date, status=goal.status,
        contributions=len(goal.contributions), days_left=days_left, overdue=bool(overdue), monthly_needed=monthly_needed,
        recent_monthly_average=recent_average, on_track=on_track, notes=notes)


class GoalService:
    def __init__(self, goals: SavingsGoalRepository) -> None:
        self._goals = goals

    async def create(self, user_id: ObjectId, data: f.SavingsGoalIn) -> SavingsGoal:
        created = await self._goals.create(user_id, {
            "name": data.name, "currency": data.currency, "target_amount": data.target_amount, "saved_amount": data.saved_amount,
            "target_date": data.target_date[:10] if data.target_date else None})
        audit("finance_goal_created", user_id=str(user_id), goal_id=str(created.id))
        return await self._complete_if_reached(user_id, created)  # already saved the full amount: it starts out complete

    async def list_goals(self, user_id: ObjectId, *, include_completed: bool = False) -> list[SavingsGoal]:
        return await self._goals.all_for_user(user_id, include_inactive=include_completed)

    async def get(self, user_id: ObjectId, goal_id: ObjectId) -> SavingsGoal | None:
        return await self._goals.get(user_id, goal_id)

    async def resolve(self, user_id: ObjectId, ref: str, *, active_only: bool = False) -> SavingsGoal:
        if is_object_id(ref):
            found = await self._goals.get(user_id, ObjectId(ref.strip()))
            matches = [found] if found and (not active_only or found.status == "active") else []
            return choose_one(matches, ref, "savings goal", lambda g: g.name)
        needle = ref.strip().lower()
        pool = await self._goals.all_for_user(user_id, include_inactive=not active_only)
        return choose_one([g for g in pool if needle in g.name.lower()], ref, "savings goal", lambda g: g.name)

    async def update_by_ref(self, user_id: ObjectId, ref: str, patch: f.SavingsGoalPatch) -> SavingsGoal:
        return await self.update(user_id, (await self.resolve(user_id, ref)).id, patch)

    async def update(self, user_id: ObjectId, goal_id: ObjectId, patch: f.SavingsGoalPatch) -> SavingsGoal:
        current = await self._goals.get(user_id, goal_id)
        if current is None:
            from app.core.errors import RecordNotFoundError
            raise RecordNotFoundError("I couldn't find that savings goal.")
        changes: dict[str, Any] = {}
        if patch.name is not None:
            changes["name"] = " ".join(patch.name.split())
        if patch.target_amount is not None:
            changes["target_amount"] = patch.target_amount
        if patch.target_date is not None:
            changes["target_date"] = patch.target_date[:10]
        if patch.clear_target_date:
            changes["target_date"] = None
        if patch.status == "active" and current.status != "active" and saved_total(current) >= (patch.target_amount or current.target_amount):
            raise ToolValidationError("This goal has already reached its target. Raise the target amount to reopen it.")
        if patch.status is not None and patch.status != current.status:
            changes["status"] = patch.status
            changes["completed_at"] = utcnow() if patch.status == "completed" else None
        updated = await self._goals.patch(user_id, goal_id, changes)
        assert updated is not None
        updated = await self._complete_if_reached(user_id, updated)  # raising the saved total or lowering the target can finish it
        audit("finance_goal_updated", user_id=str(user_id), goal_id=str(goal_id), fields=sorted(changes))
        return updated

    async def contribute(self, user_id: ObjectId, tz: str, ref: str, data: f.ContributionIn) -> tuple[SavingsGoal, bool]:
        """(goal, completed_by_this). Only active goals take contributions."""
        goal = await self.resolve(user_id, ref)
        return await self.contribute_to(user_id, tz, goal, data)

    async def contribute_to(self, user_id: ObjectId, tz: str, goal: SavingsGoal, data: f.ContributionIn) -> tuple[SavingsGoal, bool]:
        if goal.status != "active":
            raise ToolValidationError(f"'{goal.name}' is {goal.status}, so it can't take new contributions. Reopen it first.")
        entry = {"amount": str(data.amount), "date": (data.date or local_today(tz).isoformat())[:10],
                 "note": " ".join(data.note.split()) if data.note else None, "at": utcnow()}
        updated = await self._goals.add_contribution(user_id, goal.id, entry)
        if updated is None:
            raise ToolValidationError("That goal can no longer take contributions.")
        finished = await self._complete_if_reached(user_id, updated)
        audit("finance_goal_contribution", user_id=str(user_id), goal_id=str(goal.id))
        return finished, finished.status == "completed" and updated.status != "completed"

    async def _complete_if_reached(self, user_id: ObjectId, goal: SavingsGoal) -> SavingsGoal:
        if goal.status == "active" and saved_total(goal) >= goal.target_amount:
            done = await self._goals.patch(user_id, goal.id, {"status": "completed", "completed_at": utcnow()})
            return done or goal
        return goal
