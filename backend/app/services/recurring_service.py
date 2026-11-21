"""Recurring-payment detection from recorded transactions: deterministic, evidence-based, never invented.

A group of at least `min_occurrences` transactions with the same normalized description and currency is listed only if its
gaps cluster around one known frequency and its amounts are consistent. Everything listed carries the evidence behind it.
"""
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from statistics import median

from bson import ObjectId

from app.models.finance import Transaction
from app.repositories.finance_repository import TransactionRepository
from app.schemas import analytics as a
from app.utils.money import fmt
from app.utils.periods import local_today

CENT = Decimal("0.01")
# name, typical days, accepted median gap range, factor to convert one payment to a per-month amount
FREQUENCIES = [
    ("weekly", 7, (6, 8), Decimal(52) / Decimal(12)),
    ("biweekly", 14, (13, 16), Decimal(26) / Decimal(12)),
    ("monthly", 30, (27, 34), Decimal(1)),
    ("quarterly", 91, (85, 95), Decimal(1) / Decimal(3)),
    ("yearly", 365, (360, 370), Decimal(1) / Decimal(12)),
]
REGULAR_SHARE = 0.7  # at least this share of the gaps must fit the frequency
MAX_AMOUNT_SPREAD = Decimal("0.25")  # payments may differ from the typical amount by up to 25% (variable bills)
STABLE_SPREAD = Decimal("0.05")


def _median_amount(values: list[Decimal]) -> Decimal:
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else ((ordered[mid - 1] + ordered[mid]) / 2).quantize(CENT, ROUND_HALF_UP)


def months_back(today: date, months: int) -> date:
    first = today.replace(day=1)
    for _ in range(months):
        first = (first - timedelta(days=1)).replace(day=1)
    return first


class RecurringService:
    def __init__(self, transactions: TransactionRepository) -> None:
        self._tx = transactions

    async def detect(self, user_id: ObjectId, tz: str, data: a.RecurringIn) -> a.RecurringOut:
        today = local_today(tz)
        since = months_back(today, data.lookback_months)
        rows, truncated = await self._tx.scan(user_id, type=data.type, start=since.isoformat(), end=today.isoformat())
        groups: dict[tuple[str, str], list[Transaction]] = defaultdict(list)
        for t in rows:
            if t.description_key:
                groups[(t.description_key, t.currency)].append(t)
        items = [item for group in groups.values() if (item := self._analyse(group, today, data.min_occurrences))]
        items.sort(key=lambda i: (i.currency, -i.monthly_equivalent, i.description))
        totals: dict[str, list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0)])
        for i in items:
            if i.active:
                totals[i.currency][0] += i.monthly_equivalent
                totals[i.currency][1] += 1
        coverage = a.Coverage(
            has_data=bool(rows), transactions=len(rows), first_date=rows[-1].occurred_on if rows else None,
            last_date=rows[0].occurred_on if rows else None, truncated=truncated,
            earliest_record=await self._tx.earliest_date(user_id))
        notes = [f"Based only on your recorded {data.type}s from {since.isoformat()} to {today.isoformat()}. A pattern needs at least "
                 f"{data.min_occurrences} similar payments at regular intervals; nothing is assumed beyond that."]
        if not rows:
            notes.append("No transactions are recorded in this window, so there is nothing to analyse. That is not the same as having no recurring payments.")
        elif not items:
            notes.append("No recurring pattern was found in the recorded data.")
        if truncated:
            notes.append("More transactions exist than could be read, so some patterns may be missing.")
        return a.RecurringOut(
            type=data.type, items=items, coverage=coverage, notes=notes,
            totals=[a.CurrencyRecurringTotal(currency=c, monthly_total=(v[0]).quantize(CENT, ROUND_HALF_UP), active_items=int(v[1]))
                    for c, v in sorted(totals.items())])

    @staticmethod
    def _analyse(group: list[Transaction], today: date, min_occurrences: int) -> a.RecurringItem | None:
        if len(group) < min_occurrences:
            return None
        ordered = sorted(group, key=lambda t: t.occurred_on)
        dates = [date.fromisoformat(t.occurred_on) for t in ordered]
        gaps = [g for g in ((b - x).days for x, b in zip(dates, dates[1:])) if g > 0]  # same-day entries are not a cycle
        if len(gaps) < min_occurrences - 1:
            return None
        typical_gap = median(gaps)
        match = next((f for f in FREQUENCIES if f[2][0] <= typical_gap <= f[2][1]), None)
        if match is None:
            return None
        name, days, (lo, hi), factor = match
        regular = sum(1 for g in gaps if lo <= g <= hi) / len(gaps)
        if regular < REGULAR_SHARE:
            return None
        amounts = [t.amount for t in ordered]
        typical = _median_amount(amounts)
        spread = max(abs(x - typical) / typical for x in amounts)
        if spread > MAX_AMOUNT_SPREAD:
            return None
        stable = spread <= STABLE_SPREAD
        confidence = ("high" if len(ordered) >= 5 and stable and regular >= 0.9
                      else "medium" if len(ordered) >= 4 and regular >= 0.8 else "low")
        last = ordered[-1]
        evidence = (f"{len(ordered)} payments, about every {int(typical_gap)} days; {int(regular * 100)}% of the gaps fit a {name} "
                    f"pattern; amounts within {int(spread * 100)}% of {fmt(typical, last.currency)}.")
        return a.RecurringItem(
            description=last.description or last.description_key, currency=last.currency, frequency=name, typical_amount=typical,
            monthly_equivalent=(typical * factor).quantize(CENT, ROUND_HALF_UP), occurrences=len(ordered),
            last_date=last.occurred_on, next_expected=(dates[-1] + timedelta(days=int(typical_gap))).isoformat(),
            active=(today - dates[-1]).days <= days * 1.5, amount_stable=stable, confidence=confidence, evidence=evidence)
