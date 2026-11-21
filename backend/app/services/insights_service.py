"""Financial insights: deterministic detectors over recorded data; an LLM may only reword the result.

Rules every insight follows:
  * it states the exact figures it is based on (`supporting_data`), the period, and how they were combined (`calculation`);
  * it is produced only when there is enough recorded data, and says what it cannot know (`limitations`);
  * trends are never invented from thin data: each detector has a minimum number of transactions or months, and a check that
    does not have enough data is reported in `notes` instead of guessed at.
"""
import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from bson import ObjectId

from app.models.insights import Insight
from app.repositories.insight_repository import InsightRepository
from app.schemas import analytics as a
from app.schemas import finance as f
from app.schemas import insights as s
from app.services.analytics_service import AnalyticsService
from app.services.budget_service import BudgetService
from app.services.goal_service import GoalService, goal_view
from app.services.insight_explainer import InsightExplainer
from app.services.recurring_service import RecurringService
from app.utils.money import fmt
from app.utils.periods import PeriodWindow, local_today, previous_bounds, resolve_period

SPEND_CHANGE_PERCENT = 20  # a change of at least this size is worth saying
SPEND_WARNING_PERCENT = 50
CATEGORY_INCREASE_PERCENT = 30
CATEGORY_INCREASE_SHARE = Decimal("0.05")  # ...and at least 5% of last period's total spending (ignores trivial categories)
UNUSUAL_FACTOR = Decimal("1.5")  # a category already 50% above its three-month average
MIN_TRANSACTIONS = 3  # per period, for a comparison to mean anything
MIN_CATEGORY_TRANSACTIONS = 2
MAX_EXPLANATIONS = 5  # model calls per request
SEVERITY_ORDER = {"warning": 0, "notice": 1, "info": 2}


@dataclass
class Draft:
    type: str
    scope: str  # what the insight is about (a category, a budget id, ...); part of its identity
    severity: str
    title: str
    summary: str
    currency: str | None
    supporting_data: dict[str, Any]
    calculation: str
    limitations: list[str]
    confidence: str
    key: str = field(init=False)

    def __post_init__(self) -> None:
        self.key = f"{self.type}:{self.scope}"


def confidence_for(*counts: int) -> str:
    smallest = min(counts)
    return "high" if smallest >= 10 else "medium" if smallest >= 5 else "low"


def pct(now: Decimal, before: Decimal) -> int:
    return int((now - before) * 100 / before)


def month_ranges_before(start: date, count: int) -> list[tuple[date, date]]:
    out, cursor = [], start
    for _ in range(count):
        s0, e0 = previous_bounds("monthly", cursor)
        out.append((s0, e0))
        cursor = s0
    return out


class InsightsService:
    def __init__(self, *, analytics: AnalyticsService, budgets: BudgetService, recurring: RecurringService, goals: GoalService,
                 insights: InsightRepository, explainer: InsightExplainer | None = None) -> None:
        self._analytics = analytics
        self._budgets = budgets
        self._recurring = recurring
        self._goals = goals
        self._repo = insights
        self._explainer = explainer

    # ------------------------------------------------------------------ public
    async def generate(self, user_id: ObjectId, tz: str, spec: s.InsightsIn) -> s.InsightsOut:
        today = local_today(tz)
        window = resolve_period(spec.period, today)
        label = s.InsightPeriod(label=window.label, start=window.start.isoformat(), end=window.end.isoformat())
        if not await self._analytics.has_any_transactions(user_id):
            return s.InsightsOut(period=label, insights=[], notes=["You have not recorded any transactions yet, so there are no insights."])
        notes: list[str] = []
        drafts: list[Draft] = []
        cur_start, cur_end = window.start, min(window.end, today)
        prev_start, prev_end, basis = window.comparison()
        cur = await self._by_category(user_id, tz, cur_start, cur_end)
        prev = await self._by_category(user_id, tz, prev_start, prev_end)
        drafts += self._spending_change(window, cur, prev, basis, notes)
        drafts += self._category_increase(window, cur, prev, basis, notes)
        drafts += await self._unusual_categories(user_id, tz, window, cur, notes)
        drafts += await self._recurring_payments(user_id, tz, window, notes)
        drafts += await self._cashflow(user_id, tz, window, notes)
        if spec.period == "month":  # budgets and goals describe *now*, so they only belong in the current-period view
            drafts += await self._budget_alerts(user_id, tz, window, notes)
            drafts += await self._goal_alerts(user_id, today, window, notes)
        stored = [await self._store(user_id, window, d) for d in drafts]
        shown = [i for i in stored if spec.include_dismissed or not i.dismissed]
        shown.sort(key=lambda i: (SEVERITY_ORDER[i.severity], i.title))
        if spec.explain and self._explainer:
            for insight in [i for i in shown if not i.explanation and not i.explain_failed][:MAX_EXPLANATIONS]:
                text = await self._explainer.explain(insight)
                await self._repo.set_explanation(user_id, insight.id, text)  # None records a rejected attempt
                if text:
                    insight.explanation, insight.explanation_source = text, "llm"
        if not shown:
            notes.append("Nothing unusual stood out in the recorded data for this period.")
        return s.InsightsOut(period=label, insights=[self._out(i) for i in shown], notes=notes)

    async def dismiss(self, user_id: ObjectId, insight_id: ObjectId) -> bool:
        return await self._repo.dismiss(user_id, insight_id)

    # ------------------------------------------------------------------ data access
    async def _by_category(self, user_id: ObjectId, tz: str, start: date, end: date) -> dict[str, dict[str, Any]]:
        """{currency: {"total": Decimal, "count": int, "categories": {name: (amount, count)}}} for posted expenses."""
        if end < start:
            return {}
        out = await self._analytics.categories(user_id, tz, a.CategoriesIn(from_date=start.isoformat(), to_date=end.isoformat(),
                                                                           type="expense"))
        return {c.currency: {"total": c.total, "count": sum(r.transactions for r in c.rows),
                             "categories": {r.category: (r.amount, r.transactions) for r in c.rows}} for c in out.currencies}

    # ------------------------------------------------------------------ detectors
    def _spending_change(self, w: PeriodWindow, cur, prev, basis: str, notes: list[str]) -> list[Draft]:
        out, skipped = [], False
        for currency, now in sorted(cur.items()):
            before = prev.get(currency)
            if not before or before["total"] <= 0 or now["count"] < MIN_TRANSACTIONS or before["count"] < MIN_TRANSACTIONS:
                skipped = True
                continue
            change = pct(now["total"], before["total"])
            if abs(change) < SPEND_CHANGE_PERCENT:
                continue
            same_days = "the same days of the previous period" if basis == "same_elapsed_days" else "the previous period"
            direction = "up" if change > 0 else "down"
            out.append(Draft(
                "spending_change", f"{w.kind}:{currency}", ("warning" if change >= SPEND_WARNING_PERCENT else "notice") if change > 0 else "info",
                f"Spending is {direction} {abs(change)}% compared with {same_days}",
                f"{fmt(now['total'], currency)} spent in {w.label} versus {fmt(before['total'], currency)} in {same_days} "
                f"({change:+d}%).", currency,
                {"current_expense": str(now["total"]), "previous_expense": str(before["total"]), "change_percent": change,
                 "current_transactions": now["count"], "previous_transactions": before["count"]},
                "(current spending - previous spending) / previous spending x 100, rounded toward zero to a whole percent",
                ([f"{w.label.capitalize()} is still in progress, so it is compared with the same number of days."]
                 if basis == "same_elapsed_days" else []) + ["Only recorded, posted expenses are counted."],
                confidence_for(now["count"], before["count"])))
        if skipped and not out:
            notes.append(f"A spending comparison needs at least {MIN_TRANSACTIONS} expenses in both periods.")
        return out

    def _category_increase(self, w: PeriodWindow, cur, prev, basis: str, notes: list[str]) -> list[Draft]:
        out = []
        for currency, now in sorted(cur.items()):
            before = prev.get(currency)
            if not before or before["total"] <= 0 or now["count"] < MIN_TRANSACTIONS or before["count"] < MIN_TRANSACTIONS:
                continue  # as for the overall comparison: too few expenses in either period to call any category a trend
            found = []
            for name, (amount, count) in now["categories"].items():
                old, old_count = before["categories"].get(name, (Decimal(0), 0))
                if old <= 0 or count < MIN_CATEGORY_TRANSACTIONS:
                    continue
                increase = amount - old
                if increase > 0 and pct(amount, old) >= CATEGORY_INCREASE_PERCENT and increase >= before["total"] * CATEGORY_INCREASE_SHARE:
                    found.append((increase, name, amount, old, count, old_count))
            for increase, name, amount, old, count, old_count in sorted(found, reverse=True)[:3]:
                change = pct(amount, old)
                out.append(Draft(
                    "category_increase", f"{w.kind}:{currency}:{name}", "notice", f"{name.capitalize()} spending increased by {change}%",
                    f"{fmt(amount, currency)} on {name} in {w.label} versus {fmt(old, currency)} in the comparison period (+{change}%).",
                    currency, {"category": name, "current": str(amount), "previous": str(old), "increase": str(increase),
                               "change_percent": change, "current_transactions": count, "previous_transactions": old_count},
                    "(current category spending - previous category spending) / previous x 100; listed only if the increase is at least "
                    "5% of the previous period's total spending",
                    ["Categories with fewer than two transactions this period are not assessed."]
                    + (["Compared over the same number of days."] if basis == "same_elapsed_days" else []),
                    confidence_for(count, old_count)))
        return out

    async def _unusual_categories(self, user_id: ObjectId, tz: str, w: PeriodWindow, cur, notes: list[str]) -> list[Draft]:
        history = [await self._by_category(user_id, tz, s0, e0) for s0, e0 in month_ranges_before(w.start, 3)]
        out, enough = [], False
        for currency, now in sorted(cur.items()):
            months = [h.get(currency) for h in history]
            if any(m is None or m["count"] < MIN_TRANSACTIONS for m in months):
                continue  # all three earlier months must have real data, or "unusual" has no baseline
            enough = True
            found = []
            for name, (amount, count) in now["categories"].items():
                average = sum((m["categories"].get(name, (Decimal(0), 0))[0] for m in months), Decimal(0)) / 3
                if average > 0 and count >= MIN_TRANSACTIONS and amount > average * UNUSUAL_FACTOR:
                    found.append((amount - average, name, amount, average, count))
            for excess, name, amount, average, count in sorted(found, reverse=True)[:2]:
                out.append(Draft(
                    "unusual_category", f"{w.kind}:{currency}:{name}", "notice", f"{name.capitalize()} is unusually high",
                    f"{fmt(amount, currency)} spent on {name} so far in {w.label}, already above the {fmt(average.quantize(Decimal('0.01')), currency)} "
                    "monthly average of the previous three months.", currency,
                    {"category": name, "current": str(amount), "three_month_average": str(average.quantize(Decimal("0.01"))),
                     "current_transactions": count},
                    "average of the category's spending in the three full months before this period; flagged when this period's "
                    "spending so far is more than 1.5 times that average",
                    ["Needs three earlier months with recorded spending.", "A one-off large purchase can trigger this."], "medium"))
        if not enough:
            notes.append("'Unusually high' checks need three earlier months with at least "
                         f"{MIN_TRANSACTIONS} recorded expenses each.")
        return out

    async def _recurring_payments(self, user_id: ObjectId, tz: str, w: PeriodWindow, notes: list[str]) -> list[Draft]:
        found = await self._recurring.detect(user_id, tz, a.RecurringIn())
        out = []
        for total in found.totals:
            items = [i for i in found.items if i.currency == total.currency and i.active and i.confidence in ("high", "medium")]
            if not items:
                continue
            out.append(Draft(
                "recurring_payments", f"{w.kind}:{total.currency}", "info",
                f"{len(items)} recurring payment(s) detected, about {fmt(total.monthly_total, total.currency)} a month",
                "Regular payments found in your records: " + "; ".join(
                    f"{i.description} ({i.frequency}, about {fmt(i.typical_amount, i.currency)})" for i in items[:5])
                + (f" and {len(items) - 5} more." if len(items) > 5 else "."), total.currency,
                {"items": [{"description": i.description, "frequency": i.frequency, "typical_amount": str(i.typical_amount),
                            "next_expected": i.next_expected, "occurrences": i.occurrences} for i in items[:10]],
                 "monthly_total": str(total.monthly_total), "count": len(items)},
                "payments with the same description at regular intervals (at least 3), each converted to a per-month amount and summed",
                ["Detected only from recorded transactions: unrecorded payments are not included.",
                 "Only active, medium or high confidence patterns are counted."], "medium"))
        return out

    async def _cashflow(self, user_id: ObjectId, tz: str, w: PeriodWindow, notes: list[str]) -> list[Draft]:
        trend = await self._analytics.trends(user_id, tz, a.TrendsIn(months=4 if w.kind == "month" else 5))
        out, assessed = [], False
        for c in trend.currencies:
            full = [p for p in c.points if not p.in_progress and p.end < w.start.isoformat()][-3:]
            if len(full) < 3 or any(p.transactions < MIN_TRANSACTIONS or Decimal(p.income) <= 0 for p in full):
                continue
            assessed = True
            nets = [Decimal(p.net) for p in full]
            rates = [(Decimal(p.net) * 100 / Decimal(p.income)) for p in full]
            months = [p.month for p in full]
            if all(n < 0 for n in nets):
                out.append(Draft(
                    "negative_cashflow", c.currency, "warning", "You spent more than you earned for three months in a row",
                    f"Net cash flow was {', '.join(fmt(n, c.currency) for n in nets)} in {', '.join(months)}.", c.currency,
                    {"months": months, "net": [str(n) for n in nets]}, "income - expenses for each of the three full months",
                    ["Counts only recorded income and expenses; unrecorded income would change this."], "high"))
            elif (rates[0] < rates[1] < rates[2] or rates[0] > rates[1] > rates[2]) and abs(rates[2] - rates[0]) >= 5:
                better = rates[2] > rates[0]
                shown = [f"{r.quantize(Decimal('0.01'))}%" for r in rates]
                out.append(Draft(
                    "savings_rate_trend", c.currency, "info", f"Your savings rate is {'improving' if better else 'declining'}",
                    f"Savings rate was {', '.join(shown)} in {', '.join(months)}.", c.currency,
                    {"months": months, "savings_rate_percent": [str(r.quantize(Decimal("0.01"))) for r in rates]},
                    "(income - expenses) / income x 100 for each of the three full months; shown when it moves the same way "
                    "each month by at least 5 points overall", ["Needs recorded income in each of the three months."], "medium"))
        if not assessed:
            notes.append("Cash-flow trends need income and at least "
                         f"{MIN_TRANSACTIONS} transactions recorded in each of the last three full months.")
        return out

    async def _budget_alerts(self, user_id: ObjectId, tz: str, w: PeriodWindow, notes: list[str]) -> list[Draft]:
        out = []
        for period in ("monthly", "weekly"):
            for item in await self._budgets.status(user_id, tz, f.BudgetStatusIn(period=period)):
                if item.alert_level == "ok":
                    continue
                b = item.budget
                out.append(Draft(
                    "budget_alert", f"{b.id}", "warning" if item.alert_level == "over" else "notice",
                    f"{b.category.capitalize()} {b.period} budget: {'over budget' if item.over_budget else str(max(item.crossed_thresholds)) + '% used'}",
                    item.warnings[0], b.currency,
                    {"budget_id": b.id, "category": b.category, "period": b.period, "limit": str(b.limit), "spent": str(item.spent),
                     "remaining": str(item.remaining), "percent_used": item.percent_used, "crossed_thresholds": item.crossed_thresholds,
                     "transactions_counted": item.transactions_counted, "period_start": item.period_start, "period_end": item.period_end},
                    "spent / limit x 100 for recorded, posted expenses in the budget's category and currency this period",
                    ["The budget period is still in progress."], "high" if item.transactions_counted >= 5 else "medium"))
        return out

    async def _goal_alerts(self, user_id: ObjectId, today: date, w: PeriodWindow, notes: list[str]) -> list[Draft]:
        out = []
        for goal in await self._goals.list_goals(user_id):
            v = goal_view(goal, today)
            base = {"goal_id": v.id, "name": v.name, "target": str(v.target), "saved": str(v.saved), "percent": v.percent}
            if v.overdue:
                out.append(Draft("goal_overdue", v.id, "warning", f"'{v.name}' passed its target date", f"{fmt(v.saved, v.currency)} of "
                                 f"{fmt(v.target, v.currency)} saved ({v.percent}%); the target date {v.target_date} has passed.", v.currency,
                                 {**base, "target_date": v.target_date}, "saved total vs target on the target date", [], "high"))
            elif v.on_track is False and v.monthly_needed is not None and v.recent_monthly_average is not None:
                out.append(Draft("goal_behind", v.id, "notice", f"'{v.name}' is behind schedule", f"About {fmt(v.monthly_needed, v.currency)} a "
                                 f"month is needed to reach {fmt(v.target, v.currency)} by {v.target_date}, but recent contributions average "
                                 f"{fmt(v.recent_monthly_average, v.currency)} a month.", v.currency,
                                 {**base, "monthly_needed": str(v.monthly_needed), "recent_monthly_average": str(v.recent_monthly_average),
                                  "target_date": v.target_date}, "remaining / months left (rounded up) vs contributions in the last 90 days / 3",
                                 ["Based on contributions recorded in the last 90 days."], "medium"))
            elif v.percent >= 90 and v.remaining > 0:
                out.append(Draft("goal_close", v.id, "info", f"'{v.name}' is almost there", f"{fmt(v.saved, v.currency)} of "
                                 f"{fmt(v.target, v.currency)} saved ({v.percent}%); {fmt(v.remaining, v.currency)} to go.", v.currency,
                                 {**base, "remaining": str(v.remaining)}, "saved total / target x 100", [], "high"))
        return out

    # ------------------------------------------------------------------ persistence and output
    async def _store(self, user_id: ObjectId, w: PeriodWindow, d: Draft) -> Insight:
        data_hash = hashlib.sha256(json.dumps(d.supporting_data, sort_keys=True, default=str).encode()).hexdigest()
        return await self._repo.upsert(user_id, f"{d.key}", {
            "type": d.type, "severity": d.severity, "title": d.title, "summary": d.summary,
            "period": {"label": w.label, "start": w.start.isoformat(), "end": w.end.isoformat()}, "currency": d.currency,
            "supporting_data": d.supporting_data, "calculation": d.calculation, "limitations": d.limitations,
            "confidence": d.confidence, "data_hash": data_hash})

    @staticmethod
    def _out(i: Insight) -> s.InsightOut:
        return s.InsightOut(
            id=str(i.id), type=i.type, severity=i.severity, title=i.title, summary=i.summary, period=s.InsightPeriod(**i.period),
            currency=i.currency, supporting_data=i.supporting_data, calculation=i.calculation, limitations=i.limitations,
            confidence=i.confidence, explanation=i.explanation, explanation_source=i.explanation_source, dismissed=i.dismissed)
