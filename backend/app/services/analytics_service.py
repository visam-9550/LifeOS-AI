"""Deterministic financial analytics. All numbers are exact Decimal sums over recorded, POSTED transactions in the user's
local-date periods. An LLM is never involved in an amount, and a period with no records is reported as 'no data', not zero."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from bson import ObjectId

from app.models.finance import Transaction
from app.repositories.finance_repository import TransactionRepository
from app.schemas import analytics as a
from app.services.categorization_service import CategorizationService
from app.services.finance_taxonomy import CATEGORY_GROUPS
from app.utils.periods import PeriodWindow, last_periods, local_today, resolve_period

CENT = Decimal("0.01")
TOP_CATEGORIES = 5


@dataclass(frozen=True)
class CategoryFilter:
    categories: frozenset[str]
    subcategory: str | None
    included: list[str]  # what the user's word covered, shown back to them

    def matches(self, t: Transaction) -> bool:
        return t.category in self.categories or (self.subcategory is not None and t.subcategory == self.subcategory)


def _pct(part: Decimal, whole: Decimal) -> int:
    return int(part * 100 / whole) if whole else 0


def _change(now: Decimal, before: Decimal) -> int | None:
    return int((now - before) * 100 / before) if before else None


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, ROUND_HALF_UP)


class AnalyticsService:
    def __init__(self, transactions: TransactionRepository, categorization: CategorizationService) -> None:
        self._tx = transactions
        self._cat = categorization

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _window(tz: str, spec: a.PeriodIn) -> PeriodWindow:
        start = date.fromisoformat(spec.from_date[:10]) if spec.from_date else None
        end = date.fromisoformat(spec.to_date[:10]) if spec.to_date else None
        return resolve_period(spec.period, local_today(tz), start, end)

    async def _category_filter(self, user_id: ObjectId, text: str | None) -> CategoryFilter | None:
        if not text:
            return None
        norm = " ".join(text.lower().split())
        slug, recognized = await self._cat.resolve(user_id, text)
        if not recognized and norm in CATEGORY_GROUPS:  # a user's own category of that name would have been "recognized"
            members = CATEGORY_GROUPS[norm]
            return CategoryFilter(frozenset({*members, norm}), None, list(members))
        if recognized:
            return CategoryFilter(frozenset({slug}), None, [slug])
        found = await self._cat.find_subcategory(user_id, text)
        if found:
            return CategoryFilter(frozenset(), found[1], [found[1]])
        return CategoryFilter(frozenset({slug}), None, [slug])  # the user's own free-text category, matched as typed

    async def _coverage(self, user_id: ObjectId, window_start: str, posted: list[Transaction], pending: int, truncated: bool) -> a.Coverage:
        earliest = await self._tx.earliest_date(user_id)
        dates = sorted(t.occurred_on for t in posted)
        return a.Coverage(
            has_data=bool(posted), transactions=len(posted), first_date=dates[0] if dates else None,
            last_date=dates[-1] if dates else None, earliest_record=earliest,
            starts_before_first_record=bool(earliest and window_start < earliest), pending_excluded=pending, truncated=truncated)

    @staticmethod
    def _notes(window: PeriodWindow, coverage: a.Coverage, currencies: int, extra: list[str] | None = None) -> list[str]:
        notes: list[str] = []
        if not coverage.earliest_record:
            notes.append("You have not recorded any transactions yet, so there is nothing to analyse.")
        elif not coverage.has_data:
            notes.append(f"No transactions are recorded for {window.label}. That is not the same as spending nothing: "
                         "nothing was entered for this period.")
        if window.in_progress:
            notes.append(f"{window.label.capitalize()} is still in progress ({window.elapsed_days} of {window.total_days} days).")
        if coverage.starts_before_first_record and coverage.has_data:
            notes.append(f"Your earliest recorded transaction is {coverage.earliest_record}, so {window.label} may be incomplete.")
        if coverage.truncated:
            notes.append("More transactions exist than could be read, so totals are lower bounds.")
        if coverage.pending_excluded:
            notes.append(f"{coverage.pending_excluded} pending transaction(s) are not counted until they are posted.")
        if currencies > 1:
            notes.append("Amounts are shown per currency; they are never converted or added together.")
        return notes + (extra or [])

    async def _posted(self, user_id: ObjectId, start: date, end: date, flt: CategoryFilter | None, currency: str | None,
                      kind: str | None = None) -> tuple[list[Transaction], int, bool]:
        rows, truncated = await self._tx.scan(user_id, type=kind, start=start.isoformat(), end=end.isoformat(), include_pending=True)
        rows = [t for t in rows if (currency is None or t.currency == currency) and (flt is None or flt.matches(t))]
        posted = [t for t in rows if t.status == "posted"]
        return posted, len(rows) - len(posted), truncated

    @staticmethod
    def _totals(rows: list[Transaction]) -> dict[str, tuple[Decimal, Decimal]]:
        totals: dict[str, list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0)])
        for t in rows:
            totals[t.currency][0 if t.type == "income" else 1] += t.amount
        return {c: (v[0], v[1]) for c, v in totals.items()}

    @staticmethod
    def _info(w: PeriodWindow) -> a.PeriodInfo:
        return a.PeriodInfo(kind=w.kind, label=w.label, start=w.start.isoformat(), end=w.end.isoformat(),
                            in_progress=w.in_progress, elapsed_days=w.elapsed_days, total_days=w.total_days)

    # ------------------------------------------------------------------ summary
    async def summary(self, user_id: ObjectId, tz: str, spec: a.SummaryIn) -> a.SummaryOut:
        window = self._window(tz, spec)
        flt = await self._category_filter(user_id, spec.category)
        posted, pending, truncated = await self._posted(user_id, window.start, window.end, flt, spec.currency)

        # Comparison window: an in-progress month/week/year is compared with the same number of days of the previous one.
        prev_start, prev_end = window.previous()
        basis = "full_period"
        if window.in_progress and window.base != "custom" and window.elapsed_days < window.total_days:
            prev_end = min(prev_end, prev_start + timedelta(days=window.elapsed_days - 1))
            basis = "same_elapsed_days"
        before, _, before_truncated = await self._posted(user_id, prev_start, prev_end, flt, spec.currency)
        truncated = truncated or before_truncated

        days = window.elapsed_days if window.in_progress else window.total_days
        per_currency = self._totals(posted)
        prev_totals = self._totals(before)
        out = []
        for currency, (income, expense) in sorted(per_currency.items()):
            mine = [t for t in posted if t.currency == currency]
            by_cat: dict[str, list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0)])
            for t in mine:
                if t.type == "expense":
                    by_cat[t.category][0] += t.amount
                    by_cat[t.category][1] += 1
            top = [a.CategoryAmount(category=c, amount=v[0], percent=_pct(v[0], expense), transactions=int(v[1]))
                   for c, v in sorted(by_cat.items(), key=lambda kv: (-kv[1][0], kv[0]))[:TOP_CATEGORIES]]
            p_income, p_expense = prev_totals.get(currency, (Decimal(0), Decimal(0)))
            comparison = a.Comparison(
                basis=basis, previous_start=prev_start.isoformat(), previous_end=prev_end.isoformat(), income=p_income,
                expense=p_expense, expense_change_percent=_change(expense, p_expense), income_change_percent=_change(income, p_income))
            out.append(a.CurrencySummary(
                currency=currency, income=income, expense=expense, net=income - expense,
                savings_rate_percent=_money((income - expense) * 100 / income) if income > 0 else None,
                average_daily_expense=_money(expense / days) if days else Decimal(0), transactions=len(mine),
                top_categories=top, comparison=comparison))
        coverage = await self._coverage(user_id, window.start.isoformat(), posted, pending, truncated)
        extra = []
        if flt and spec.category and len(flt.included) > 1:
            extra.append(f"'{spec.category}' includes: {', '.join(flt.included)}.")
        if any(c.savings_rate_percent is None for c in out):
            extra.append("A savings rate needs recorded income in the period, so it is not shown where there is none.")
        return a.SummaryOut(period=self._info(window), included_categories=flt.included if flt else None, currencies=out,
                            coverage=coverage, notes=self._notes(window, coverage, len(out), extra))

    # ------------------------------------------------------------------ trends
    async def trends(self, user_id: ObjectId, tz: str, spec: a.TrendsIn) -> a.TrendsOut:
        today = local_today(tz)
        windows = last_periods("monthly", today, spec.months)
        flt = await self._category_filter(user_id, spec.category)
        posted, pending, truncated = await self._posted(user_id, windows[0][0], windows[-1][1], flt, spec.currency)
        out = []
        for currency in sorted({t.currency for t in posted}):
            mine = [t for t in posted if t.currency == currency]
            points, previous = [], None
            for start, end in windows:
                inside = [t for t in mine if t.occurred_on[:7] == f"{start:%Y-%m}"]
                income = sum((t.amount for t in inside if t.type == "income"), Decimal(0))
                expense = sum((t.amount for t in inside if t.type == "expense"), Decimal(0))
                points.append(a.TrendPoint(
                    month=f"{start:%Y-%m}", start=start.isoformat(), end=end.isoformat(), income=income, expense=expense,
                    net=income - expense, transactions=len(inside), in_progress=start <= today <= end,
                    expense_change_percent=_change(expense, previous) if (previous is not None and inside) else None))
                previous = expense
            with_data = [p for p in points if p.transactions]
            out.append(a.CurrencyTrend(currency=currency, points=points, highest_expense_month=(
                max(with_data, key=lambda p: (p.expense, p.month)).month if with_data else None)))
        coverage = await self._coverage(user_id, windows[0][0].isoformat(), posted, pending, truncated)
        window = PeriodWindow("custom", f"the last {spec.months} months", windows[0][0], windows[-1][1], False,
                              (today - windows[0][0]).days + 1, (windows[-1][1] - windows[0][0]).days + 1, "custom")
        return a.TrendsOut(months=spec.months, currencies=out, coverage=coverage, notes=self._notes(
            window, coverage, len(out), ["The current month is still in progress, so its figures are partial."]))

    # ------------------------------------------------------------------ category breakdown
    async def categories(self, user_id: ObjectId, tz: str, spec: a.CategoriesIn) -> a.CategoriesOut:
        window = self._window(tz, spec)
        posted, pending, truncated = await self._posted(user_id, window.start, window.end, None, spec.currency, spec.type)
        out = []
        for currency in sorted({t.currency for t in posted}):
            mine = [t for t in posted if t.currency == currency]
            total = sum((t.amount for t in mine), Decimal(0))
            groups: dict[str, list[Transaction]] = defaultdict(list)
            for t in mine:
                groups[t.category].append(t)
            rows = []
            for category, items in groups.items():
                amount = sum((t.amount for t in items), Decimal(0))
                subs: dict[str, Decimal] = defaultdict(Decimal)
                for t in items:
                    if t.subcategory:
                        subs[t.subcategory] += t.amount
                rows.append(a.CategoryRow(
                    category=category, amount=amount, percent=_pct(amount, total), transactions=len(items),
                    subcategories=[a.SubcategoryAmount(subcategory=s, amount=v, percent=_pct(v, total))
                                   for s, v in sorted(subs.items(), key=lambda kv: (-kv[1], kv[0]))]))
            rows.sort(key=lambda r: (-r.amount, r.category))
            out.append(a.CurrencyCategories(currency=currency, total=total, rows=rows))
        coverage = await self._coverage(user_id, window.start.isoformat(), posted, pending, truncated)
        return a.CategoriesOut(period=self._info(window), type=spec.type, currencies=out, coverage=coverage,
                               notes=self._notes(window, coverage, len(out)))
