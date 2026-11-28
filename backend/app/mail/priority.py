"""The backend's side of "important email": fixed rules that turn the model's draft verdict and the user's own settings into the final result.

The model reads the email and drafts a verdict. These rules decide what is actually shown:
  * sender importance comes from the user's own sender list (address, domain, name, VIP), never from the model;
  * a deadline counts only if it is quoted from the email;
  * a VIP sender is never ranked below "high"; a type the user excluded is ranked low unless it is the kind of automated mail that matters (bank, invoice, security);
  * "critical" needs real support (a security alert, a quoted deadline or an urgent-category match), otherwise it is "high";
  * what the app LEARNED from corrections moves a priority by at most one level, never against an explicit setting, and only when learning is on.
Everything here is pure (no I/O) so it is easy to test.
"""
import re
from typing import Any

from app.learning.safety import quote_is_real
from app.schemas.mail_priority import (ACTION_TYPES, CATEGORY_KEYS, CATEGORY_OPTIONS, MAIL_TYPES, NEVER_CAPPED, OTHER_CATEGORIES, PreferencesIn, PriorityItemDraft, SenderPref)

LEVELS = ("low", "medium", "high", "critical")
RANK = {name: i for i, name in enumerate(LEVELS)}
SENDER_VOTES = 2  # net corrections about one sender before it is applied
CATEGORY_VOTES = 3  # net corrections about one category before it is applied
PROMO_TYPES = {"marketing", "newsletter", "social"}
PROMO_CATEGORIES = {"promotional", "newsletters", "social_media", "advertisements", "product_announcements", "unrelated_newsletters"}


def chosen_kinds(prefs: PreferencesIn) -> dict[str, str]:
    """Every way the model may name a kind of email the user chose (its label, its key, the user's own wording) -> the stored key."""
    labels = dict(CATEGORY_OPTIONS)
    out: dict[str, str] = {}
    for key in prefs.categories:
        out[key] = key
        out[labels.get(key, key).lower()] = key
    for custom in prefs.custom_categories:
        slug = custom.lower().replace(" ", "_")
        out[custom.lower()] = slug
        out[slug] = slug
    return out


def has_content(prefs: PreferencesIn) -> bool:
    """True once the user has said what MATTERS (a kind of email, a sender, a keyword or an action). Only then can mail be matched against it.
    Preferences that merely list what to rank lower do not define importance, so they alone never push everything else down."""
    return bool(prefs.categories or prefs.custom_categories or prefs.senders or prefs.keywords or prefs.action_types)


def topic_categories(prefs: PreferencesIn) -> set[str]:
    """What the model may say an email is ABOUT. Whether it is an advert or a newsletter is a separate question (the mail type), so a job alert from a job
    board is still "job_opportunities"."""
    return {*CATEGORY_KEYS, *(c.lower().replace(" ", "_") for c in prefs.custom_categories), "other"}


# "Rank lower" choices describe kinds of mail; they are checked against the mail type (and, for older verdicts, the category).
EXCLUSION_TO_KIND = {"promotional": "marketing", "advertisements": "marketing", "product_announcements": "marketing", "newsletters": "newsletter",
                     "unrelated_newsletters": "newsletter", "social_media": "social", "automated_notifications": "notification"}


def allowed_categories(prefs: PreferencesIn) -> set[str]:
    return {*CATEGORY_KEYS, *(c.lower().replace(" ", "_") for c in prefs.custom_categories), *OTHER_CATEGORIES}


_TOKEN = re.compile(r"[\w@+-]+(?:\.[\w@+-]+)*")  # words, and addresses/domains kept whole ("a@b.com", "acme.io"); sentence dots are dropped


def _words(text: str) -> str:
    return " " + " ".join(_TOKEN.findall(text.lower())) + " "


def _contains_phrase(haystack: str, phrase: str) -> bool:
    """Whole-word / whole-phrase match ("AI" does not match "said", "sam" does not match "Samsung", "letter." matches "letter")."""
    p = " ".join(_TOKEN.findall(phrase.lower()))
    return bool(p) and f" {p} " in haystack


def match_sender(prefs: PreferencesIn, email: str | None, name: str | None) -> tuple[SenderPref | None, bool]:
    """The user's sender rule that matches this sender (address beats domain beats name) and whether any VIP rule matches."""
    email = (email or "").lower()
    domain = email.rsplit("@", 1)[-1] if "@" in email else ""
    display = _words(name or "")
    best: SenderPref | None = None
    best_score = 0
    vip = False
    for s in prefs.senders:
        score = 0
        if s.kind == "email" and s.value == email:
            score = 3
        elif s.kind == "domain" and domain and (domain == s.value or domain.endswith("." + s.value)):
            score = 2
        elif s.kind == "name" and name and _contains_phrase(display, s.value):
            score = 1
        if score:
            vip = vip or s.vip
            if score > best_score:
                best, best_score = s, score
    return best, vip


def keyword_hits(prefs: PreferencesIn, text: str) -> list[str]:
    """The user's keywords that occur in the text as whole words or phrases. (Meaning is the model's job; this only makes exact hits visible.)"""
    words = _words(text)
    return [k for k in prefs.keywords if _contains_phrase(words, k)][:5]


def mail_kind(draft_kind: str, bulk_header: bool, labels: tuple[str, ...] | list[str] = ()) -> str:
    """What kind of mail this is. The model reads the content; hard evidence wins over its guess:
    an unsubscribe header means mass mail (never "personal"), and Gmail's own Promotions / Social tabs mean marketing / social.
    "transactional" (the user's own account, bill, order or application) is never overridden: receipts are often sent in bulk."""
    kind = draft_kind if draft_kind in MAIL_TYPES else ("marketing" if bulk_header else "personal")
    if kind in ("personal", "notification"):
        if "CATEGORY_PROMOTIONS" in labels:
            kind = "marketing"
        elif "CATEGORY_SOCIAL" in labels:
            kind = "social"
    if bulk_header and kind == "personal":
        kind = "newsletter"  # one-to-one mail does not carry an unsubscribe header
    return kind


# ---------------------------------------------------------------- learning from the user's corrections
VOTE_UP = {"mark_important"}
VOTE_DOWN = {"mark_not_important", "dismiss"}


def vote(event: dict[str, Any]) -> int:
    action = event.get("action")
    if action in VOTE_UP:
        return 1
    if action in VOTE_DOWN:
        return -1
    if action == "change_priority":
        return {"critical": 1, "high": 1, "low": -1}.get(event.get("priority") or "", 0)
    return 0


def tally(events: list[dict[str, Any]]) -> dict[str, dict[str, list[int]]]:
    """[up, down] per sender address and per category. Events are oldest first; a later correction of the same message replaces the earlier one."""
    latest: dict[str, dict[str, Any]] = {}
    for e in events:
        latest[e.get("message_id", "")] = e
    out: dict[str, dict[str, list[int]]] = {"sender": {}, "category": {}}
    for e in latest.values():
        v = vote(e)
        if not v:
            continue
        for kind, key in (("sender", (e.get("sender_email") or "").lower()), ("category", e.get("category") or "")):
            if key:
                counts = out[kind].setdefault(key, [0, 0])
                counts[0 if v > 0 else 1] += 1
    return out


def learned_items(counts: dict[str, dict[str, list[int]]], prefs: PreferencesIn, ignored: set[str]) -> list[dict[str, Any]]:
    """What has been learned, and whether it is APPLIED. Anything that would go against an explicit setting is shown but not applied."""
    explicit_senders = {s.value for s in prefs.senders if s.kind == "email"}
    vip_senders = {s.value for s in prefs.senders if s.kind == "email" and s.vip}
    chosen = set(prefs.categories) | {c.lower().replace(" ", "_") for c in prefs.custom_categories}
    excluded = set(prefs.exclusions) | {c.lower().replace(" ", "_") for c in prefs.custom_exclusions}
    items: list[dict[str, Any]] = []
    for kind, need in (("sender", SENDER_VOTES), ("category", CATEGORY_VOTES)):
        for key, (up, down) in counts[kind].items():
            net = up - down
            if abs(net) < need or f"{kind}:{key}" in ignored:
                continue
            direction = "up" if net > 0 else "down"
            if kind == "sender":
                blocked = key in vip_senders or (direction == "down" and key in explicit_senders)
                why = "you listed this sender yourself" if blocked else ""
            else:
                blocked = (direction == "down" and key in chosen) or (direction == "up" and key in excluded)
                why = "it conflicts with a setting you chose" if blocked else ""
            label = "important" if direction == "up" else "not important"
            note = f"You marked {up if direction == 'up' else down} similar email{'s' if (up if direction == 'up' else down) != 1 else ''} {label}."
            items.append({"kind": kind, "key": key, "direction": direction, "up": up, "down": down, "applied": prefs.learning_enabled and not blocked,
                          "note": note + (f" Not applied: {why}." if blocked else (" Learning is switched off." if not prefs.learning_enabled else ""))})
    return sorted(items, key=lambda i: (i["kind"], i["key"]))


# ---------------------------------------------------------------- the decision
def decide(draft: PriorityItemDraft, *, subject: str, body: str, sender_email: str | None, sender_name: str | None, prefs: PreferencesIn,
           learned: list[dict[str, Any]], bulk: bool = False, labels: tuple[str, ...] | list[str] = ()) -> dict[str, Any]:
    """The final, validated verdict for one email. Returns plain fields (the service adds ids and metadata).

    Matching (does this email concern something the user said matters?):
      * a sender the user listed (or a VIP) always matches, whatever kind of mail it is;
      * marketing, newsletters and social notifications never match through a keyword or an action: a course advert that says "interview" is not about
        the user's interview. They match through a listed sender, or when they really are a kind of email the user chose (job alerts for "job opportunities");
      * otherwise a chosen category or a chosen action matches; a keyword (whole word in the text, or named by the model as what the email is about)
        matches only personal or transactional mail, because an automated announcement that mentions "interview" is not about the user's interview.
    With preferences set, mail that matches nothing is low priority. Without preferences nothing matches and the general rating is kept, except that
    marketing, newsletters and social notifications are never above low.
    """
    text = f"{subject}\n{body}"
    cats = allowed_categories(prefs)
    category = draft.category if draft.category in cats else "other"
    level = RANK.get(draft.priority, 1)
    signals: list[str] = []
    kind = mail_kind(draft.mail_type, bulk, labels)
    promo = kind in PROMO_TYPES or category in PROMO_CATEGORIES

    deadline = draft.deadline_text if draft.deadline_text and quote_is_real(draft.deadline_text, text) else None  # never an invented deadline
    action = draft.action_type if draft.action_type in ACTION_TYPES else "none"
    requires = bool(draft.requires_action) and action != "none"
    if draft.requires_action and action == "none":
        action, requires = "review", True
    if not draft.requires_action or promo:
        action, requires = "none", False  # an advert's "register now" is not something the user has to do

    rule, vip = match_sender(prefs, sender_email, sender_name)
    sender_key = (sender_email or "").lower()
    configured = has_content(prefs)
    keywords = {k.lower(): k for k in prefs.keywords}
    hits = keyword_hits(prefs, text)
    related = keywords.get((draft.related_keyword or "").strip().lower())  # the model's reading of meaning, kept only if it names one of the user's own keywords
    if related and related not in hits:
        hits = [*hits, related][:5]
    chosen = set(prefs.categories) | {c.lower().replace(" ", "_") for c in prefs.custom_categories}
    names = chosen_kinds(prefs)
    kinds = list(dict.fromkeys(names[k.strip().lower()] for k in draft.matched_kinds if k.strip().lower() in names))  # only kinds the user really chose
    if category not in chosen and kinds:
        category = kinds[0]  # the kind the user chose is the most useful label to show
    kind_match = category in chosen
    excluded = (category in prefs.exclusions or category in {c.lower().replace(" ", "_") for c in prefs.custom_exclusions}
                or any(EXCLUSION_TO_KIND.get(e) == kind for e in prefs.exclusions))
    matched = False

    if rule is not None:
        matched = True
        level = max(level, RANK["high"] if requires else RANK["medium"])
        signals.append(f"From a sender you listed ({rule.role})" if rule.role != "other" else "From a sender you listed")
    if vip:
        matched = True
        level = max(level, RANK["high"])
        signals.append("From a VIP sender")
    if promo and rule is None:
        level = RANK["low"]
        signals.append({"marketing": "Marketing email", "newsletter": "Newsletter", "social": "Social media notification"}.get(kind, "Promotional email"))
        if kind_match and category not in PROMO_CATEGORIES:  # the user explicitly chose this kind (e.g. job alerts for "job opportunities"): bulk or not, it is wanted
            matched = True
            level = RANK["medium"]
            signals.append("In a category you marked important")
    else:
        if excluded and category not in NEVER_CAPPED and rule is None and not hits and not deadline:
            level = RANK["low"]
            signals.append("Matches a kind of email you asked to rank lower")
        if hits and kind not in ("personal", "transactional"):
            hits = []  # automated updates can still match through a chosen category or a listed sender, not through a word they happen to use
        if hits:
            matched = True
            level = max(level, RANK["medium"])
            signals.append("About your keyword " + ", ".join(f"“{h}”" for h in hits[:3]))
        if kind_match:
            matched = True
            level = max(level, RANK["medium"])
            signals.append("In a category you marked important")
        if requires and action in prefs.action_types:
            matched = True
            level = max(level, RANK["medium"])
            signals.append("Needs the kind of action you care about")
        if deadline:
            signals.append("Has a deadline stated in the email")
    if level == RANK["critical"] and (not (category in ("security_alerts", "deadlines_urgent") or deadline) or kind not in ("personal", "transactional")):
        level = RANK["high"]  # "critical" needs real support, and must concern the user's own matter (a general advisory is at most high)

    # a sender or kind of email the user repeatedly marked important counts as one of their own signals
    if any(i["applied"] and i["direction"] == "up" and ((i["kind"] == "sender" and i["key"] == sender_key) or (i["kind"] == "category" and i["key"] == category and not promo))
           for i in learned):
        matched = True
    # With settings in place, the settings decide what is important: mail that matches none of them is not important, however the model feels about it.
    if configured and not matched:
        level = RANK["low"]
        signals.append("Does not match your preferences")

    # learned adjustments: at most one level in total, never past an explicit setting
    delta = 0
    for item in learned:
        if not item["applied"]:
            continue
        if (item["kind"] == "sender" and item["key"] == sender_key) or (item["kind"] == "category" and item["key"] == category):
            step = 1 if item["direction"] == "up" else -1
            delta = max(-1, min(1, delta + step))
            signals.append(("Raised" if step > 0 else "Lowered") + f" because of your earlier corrections ({item['kind']})")
    if delta > 0:
        level = max(level, min(level + 1, RANK["high"]))  # learning never makes something critical
    elif delta < 0 and not vip:
        level = max(level - 1, RANK["low"])
    if vip:
        level = max(level, RANK["high"])

    importance = "vip" if vip else "high" if rule is not None else "normal"
    if importance == "normal" and any(i["applied"] and i["kind"] == "sender" and i["key"] == sender_key for i in learned):
        importance = "high" if any(i["direction"] == "up" and i["kind"] == "sender" and i["key"] == sender_key for i in learned) else "low"
    return {"priority": LEVELS[level], "is_important": level >= RANK["high"], "matches_preferences": configured and matched, "mail_type": kind, "category": category,
            "sender_importance": importance, "requires_action": requires, "action_type": action if requires else "none", "deadline": deadline, "summary": draft.summary,
            "importance_reason": draft.importance_reason, "recommended_action": draft.recommended_action if requires else "", "confidence": round(draft.confidence, 2),
            "signals": list(dict.fromkeys(signals))[:6]}
