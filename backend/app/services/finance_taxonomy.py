"""Built-in finance categories, their synonyms and deterministic keyword rules.

System categories live in code (stable slugs, no per-user copies). User-defined categories and subcategories are stored per
user in `financial_categories` and extend this set. Keyword rules are deliberately conservative: a description that matches
keywords of two different categories is treated as ambiguous, never guessed.
"""
from dataclasses import dataclass
from typing import Literal

Kind = Literal["expense", "income", "both"]


@dataclass(frozen=True)
class SystemCategory:
    slug: str
    name: str
    kind: Kind
    synonyms: tuple[str, ...] = ()
    subcategories: tuple[tuple[str, str], ...] = ()  # (slug, name)


SYSTEM_CATEGORIES: tuple[SystemCategory, ...] = (
    SystemCategory("groceries", "Food and groceries", "expense",
                   ("grocery", "food and groceries", "supermarket", "vegetables", "kirana")),
    SystemCategory("dining", "Restaurants", "expense", ("restaurant", "restaurants", "eating out", "cafe", "takeaway"),
                   (("coffee", "Coffee"), ("food_delivery", "Food delivery"))),
    SystemCategory("transport", "Transportation", "expense", ("transportation", "commute", "taxi", "cab", "metro"),
                   (("taxi", "Taxi and ride-hailing"), ("public_transport", "Public transport"), ("parking", "Parking and tolls"))),
    SystemCategory("fuel", "Fuel", "expense", ("petrol", "gas", "diesel")),
    SystemCategory("rent", "Housing and rent", "expense", ("housing", "house rent", "housing and rent", "mortgage")),
    SystemCategory("utilities", "Utilities", "expense", ("utility", "bills"),
                   (("electricity", "Electricity"), ("water", "Water"), ("internet", "Internet"), ("mobile", "Mobile"))),
    SystemCategory("healthcare", "Healthcare", "expense", ("health", "medical", "medicine", "doctor", "pharmacy")),
    SystemCategory("shopping", "Shopping", "expense", ("clothes", "clothing", "electronics")),
    SystemCategory("education", "Education", "expense", ("school", "tuition", "course", "books")),
    SystemCategory("entertainment", "Entertainment", "expense", ("movies", "games", "fun"),
                   (("subscriptions", "Subscriptions"), ("movies", "Movies and events"))),
    SystemCategory("travel", "Travel", "expense", ("trip", "vacation", "holiday", "flights", "hotel")),
    SystemCategory("insurance", "Insurance", "expense", ("premium",)),
    SystemCategory("investments", "Investments", "both", ("investment", "mutual fund", "stocks")),
    SystemCategory("salary", "Salary", "income", ("paycheck", "wages", "pay")),
    SystemCategory("business_income", "Business income", "income", ("business", "freelance", "consulting")),
    SystemCategory("other", "Other", "both", ("misc", "miscellaneous", "others")),
)
BY_SLUG = {c.slug: c for c in SYSTEM_CATEGORIES}

# slug/name/synonym (lowercase) -> slug
_LOOKUP: dict[str, str] = {}
for _c in SYSTEM_CATEGORIES:
    for _key in (_c.slug, _c.name.lower(), *_c.synonyms):
        _LOOKUP.setdefault(_key, _c.slug)


def system_slug(text: str) -> str | None:
    """Canonical system slug for a user's category word or phrase, or None if it is not a built-in category."""
    return _LOOKUP.get(" ".join(text.lower().split()))


# keyword (a word or phrase in the normalized description key) -> (category, subcategory | None)
KEYWORD_RULES: dict[str, tuple[str, str | None]] = {
    "swiggy": ("dining", "food_delivery"), "zomato": ("dining", "food_delivery"), "uber eats": ("dining", "food_delivery"),
    "starbucks": ("dining", "coffee"), "cafe coffee day": ("dining", "coffee"), "dominos": ("dining", None),
    "mcdonalds": ("dining", None), "restaurant": ("dining", None), "bigbasket": ("groceries", None),
    "grofers": ("groceries", None), "blinkit": ("groceries", None), "dmart": ("groceries", None),
    "big bazaar": ("groceries", None), "supermarket": ("groceries", None), "grocery": ("groceries", None),
    "uber": ("transport", "taxi"), "ola": ("transport", "taxi"), "rapido": ("transport", "taxi"),
    "metro": ("transport", "public_transport"), "parking": ("transport", "parking"), "fastag": ("transport", "parking"),
    "petrol": ("fuel", None), "diesel": ("fuel", None), "fuel": ("fuel", None), "shell": ("fuel", None),
    "rent": ("rent", None), "landlord": ("rent", None),
    "electricity": ("utilities", "electricity"), "water bill": ("utilities", "water"), "broadband": ("utilities", "internet"),
    "airtel": ("utilities", "mobile"), "jio": ("utilities", "mobile"), "recharge": ("utilities", "mobile"),
    "pharmacy": ("healthcare", None), "hospital": ("healthcare", None), "clinic": ("healthcare", None),
    "apollo": ("healthcare", None), "amazon": ("shopping", None), "flipkart": ("shopping", None), "myntra": ("shopping", None),
    "tuition": ("education", None), "school": ("education", None), "udemy": ("education", None), "coursera": ("education", None),
    "netflix": ("entertainment", "subscriptions"), "spotify": ("entertainment", "subscriptions"),
    "hotstar": ("entertainment", "subscriptions"), "prime video": ("entertainment", "subscriptions"),
    "cinema": ("entertainment", "movies"), "movie": ("entertainment", "movies"), "pvr": ("entertainment", "movies"),
    "irctc": ("travel", None), "flight": ("travel", None), "hotel": ("travel", None), "airbnb": ("travel", None),
    "insurance": ("insurance", None), "lic": ("insurance", None), "premium": ("insurance", None),
    "mutual fund": ("investments", None), "zerodha": ("investments", None), "sip": ("investments", None),
    "salary": ("salary", None), "payroll": ("salary", None), "freelance": ("business_income", None),
    "invoice": ("business_income", None),
}


# A word people use for several built-in categories at once. "How much did I spend on food?" means groceries + dining.
# A user's own category with the same name always takes precedence over the group.
CATEGORY_GROUPS: dict[str, tuple[str, ...]] = {"food": ("groceries", "dining"), "bills": ("utilities", "rent", "insurance"),
                                               "transport": ("transport", "fuel"), "transportation": ("transport", "fuel")}
