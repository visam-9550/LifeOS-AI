"""Text helpers for matching transaction descriptions (duplicates, recurring payments, learned category rules)."""
import re

_NOISE = {"payment", "paid", "pay", "upi", "pos", "txn", "transaction", "debit", "credit", "card", "ref", "to", "from",
          "via", "the", "and", "for", "of", "at", "in", "on", "ltd", "pvt", "inc", "llc"}


def description_key(text: str | None) -> str:
    """Stable merchant-like key: lowercase letters only, digits/punctuation and payment boilerplate removed.
    'NETFLIX 1234 Payment' and 'netflix.com 99' both become 'netflix'-style keys. Empty for empty input."""
    if not text:
        return ""
    words = [w for w in re.findall(r"[a-z]{2,}", text.lower()) if w not in _NOISE]
    return " ".join(words)[:60]


def token_overlap(a: str, b: str) -> float:
    """Jaccard similarity of two description keys (0.0 - 1.0). Two empty keys are 'unknown', not similar."""
    sa, sb = set(a.split()), set(b.split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def is_duplicate_match(candidate_key: str, key: str) -> bool:
    """Whether two descriptions (normalized keys) are close enough to call same-amount, same-day transactions duplicates:
    equal keys, at least half the words in common, or neither has a description at all."""
    return (bool(key) and candidate_key == key) or token_overlap(key, candidate_key) >= 0.5 or (not key and not candidate_key)
