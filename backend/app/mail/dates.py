"""Deterministic deadline resolution. The model reports a deadline AS WRITTEN ("Friday", "Nov 24"); this module turns it into a date, or refuses.

Relative words are resolved against the date of the email that contains them, never against today, and a deadline that cannot be resolved
unambiguously stays text only. Nothing here guesses a time of day.
"""
import re
from datetime import date, timedelta

WEEKDAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
            "mon": 0, "tue": 1, "tues": 1, "wed": 2, "thu": 3, "thur": 3, "thurs": 3, "fri": 4, "sat": 5, "sun": 6}
MONTHS = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"])}
MONTHS.update({k[:3]: v for k, v in list(MONTHS.items())})
MONTHS["sept"] = 9
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_MD = re.compile(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b")
_DM = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([A-Za-z]{3,9})\.?(?:,?\s+(\d{4}))?\b")
_TODAY = re.compile(r"\b(today|end of day|eod)\b")
_NEXT = re.compile(r"\bnext\b")


def _safe(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _month_day(month: str, day: int, year: str | None, ref: date) -> date | None:
    m = MONTHS.get(month.lower())
    if not m:
        return None
    if year:
        return _safe(int(year), m, day)
    candidate = _safe(ref.year, m, day)
    if candidate and candidate < ref - timedelta(days=30):  # "Jan 5" written in December means next year
        return _safe(ref.year + 1, m, day)
    return candidate


def resolve_deadline(text: str | None, reference: date) -> date | None:
    """A date for `text` relative to `reference` (the email's own date), or None when it is not clear enough.

    Resolved: ISO dates, "today", "tomorrow", "Nov 24", "24 November 2026", and a plain weekday ("Friday" = the next one after the email's date).
    NOT resolved (kept as text): "next Tuesday" and similar, because people mean different days by it."""
    if not text:
        return None
    t = text.strip().lower()
    if (m := _ISO.search(t)):
        return _safe(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if _TODAY.search(t):
        return reference
    if re.search(r"\btomorrow\b", t):
        return reference + timedelta(days=1)
    if (m := _MD.search(t)) and (d := _month_day(m.group(1), int(m.group(2)), m.group(3), reference)):
        return d
    if (m := _DM.search(t)) and (d := _month_day(m.group(2), int(m.group(1)), m.group(3), reference)):
        return d
    if _NEXT.search(t):
        return None
    for name, idx in WEEKDAYS.items():
        if re.search(rf"\b{name}\b", t):
            return reference + timedelta(days=(idx - reference.weekday()) % 7 or 7)
    return None
