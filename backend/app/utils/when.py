"""Date context for the language model. Models are unreliable at weekday arithmetic ("next Friday" landing on a Wednesday), so prompts get the
user's local date and an explicit table of the coming days instead of having to compute them."""
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.utils.recurrence import get_zone
from app.utils.time import utcnow


def _zone(tz: str) -> ZoneInfo:
    try:
        return get_zone(tz)
    except ValueError:
        return ZoneInfo("UTC")


def local_now_text(tz: str, now: datetime | None = None) -> str:
    local = (now or utcnow()).astimezone(_zone(tz))
    return f"{local:%A %Y-%m-%d %H:%M} ({tz})"


def date_table(tz: str, now: datetime | None = None, days: int = 14) -> str:
    """'Sun 2026-11-29 (today)', 'Mon 2026-11-30 (tomorrow)', ... for the next `days` days, plus the next week's Monday-Sunday range."""
    today = (now or utcnow()).astimezone(_zone(tz)).date()
    rows = []
    for i in range(days):
        d = today + timedelta(days=i)
        tag = " (today)" if i == 0 else " (tomorrow)" if i == 1 else ""
        rows.append(f"{d:%a} {d.isoformat()}{tag}")
    next_monday = today + timedelta(days=7 - today.weekday())
    this_monday = next_monday - timedelta(days=7)
    saturday = this_monday + timedelta(days=5)
    rows.append(f"this week = {this_monday.isoformat()} to {(next_monday - timedelta(days=1)).isoformat()} (the rest of it: {today.isoformat()} to "
                f"{(next_monday - timedelta(days=1)).isoformat()})")
    rows.append(f"next week = {next_monday.isoformat()} to {(next_monday + timedelta(days=6)).isoformat()}")
    rows.append(f"this weekend = {saturday.isoformat()} to {(saturday + timedelta(days=1)).isoformat()}; next weekend = "
                f"{(saturday + timedelta(days=7)).isoformat()} to {(saturday + timedelta(days=8)).isoformat()}")
    first = today.replace(day=1)
    prev_last = first - timedelta(days=1)
    rows.append(f"this month = {first:%B %Y}; last month = {prev_last:%B %Y} ({prev_last.replace(day=1).isoformat()} to {prev_last.isoformat()})")
    return "\n".join(rows)


# Explicit currency words/symbols -> ISO code. A currency the user did not state is never taken from the model.
_CURRENCY_WORDS = {
    "INR": r"₹|\brs\.?|\brupees?\b|\binr\b",
    "USD": r"\$|\busd\b|\bdollars?\b|\bbucks\b",
    "EUR": r"€|\beur\b|\beuros?\b",
    "GBP": r"£|\bgbp\b|\bpounds?\b",
    "AED": r"\baed\b|\bdirhams?\b",
    "JPY": r"¥|\bjpy\b|\byen\b",
    "SGD": r"\bsgd\b",
    "AUD": r"\baud\b",
    "CAD": r"\bcad\b",
}


def stated_currencies(text: str) -> set[str]:
    low = text.lower()
    return {code for code, pattern in _CURRENCY_WORDS.items() if re.search(pattern, low)} | {m.upper() for m in re.findall(r"\b[A-Za-z]{3}\b", text)
                                                                                           if m.isupper() and m in _CURRENCY_WORDS}


_TZ_CURRENCY = [("Asia/Kolkata", "INR"), ("Asia/Calcutta", "INR"), ("Asia/Dubai", "AED"), ("Asia/Singapore", "SGD"), ("Asia/Tokyo", "JPY"),
                ("Europe/London", "GBP"), ("Europe/", "EUR"), ("America/Toronto", "CAD"), ("America/Vancouver", "CAD"), ("America/", "USD"),
                ("Australia/", "AUD"), ("US/", "USD")]


def default_currency(tz: str) -> str | None:
    """The usual currency for the user's timezone (the user's profile timezone), or None when it can't be told."""
    for prefix, code in _TZ_CURRENCY:
        if tz == prefix or (prefix.endswith("/") and tz.startswith(prefix)):
            return code
    return None


_FILLER = set("""a an the i i'm im my me we our to of for on in at by from with and or as is was were be been it this that today yesterday tomorrow
record add log note save put enter create new please can could you kindly just got get received earned spent spend paid pay bought buy
income expense expenses transaction amount money cost costs worth rs inr usd eur gbp aed rupee rupees dollar dollars euro euros pound pounds""".split())


def describe_from(message: str) -> str | None:
    """What a transaction was for, from the user's own words: "Record my salary income of 50000 INR" -> "salary". None when nothing is left."""
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z'&-]*", message) if w.lower() not in _FILLER]
    text = " ".join(words[:5]).strip()
    return text[:80] or None
