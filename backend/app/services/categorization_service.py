"""Hybrid categorization: the user's own words first, then their learned rules, then built-in keyword rules, then (optionally)
an LLM suggestion, and otherwise a clarification. Nothing here changes a stored transaction: corrections only teach rules that
apply to future transactions.
"""
import logging
import re
from dataclasses import dataclass
from typing import Literal

from bson import ObjectId

from app.core.errors import (AmbiguousCategoryError, CategoryInUseError, RecordNotFoundError, ToolValidationError)
from app.core.logging import audit
from app.models.finance import UserCategory
from app.repositories.category_repository import CategoryRepository, CategoryRuleRepository
from app.repositories.finance_repository import TransactionRepository
from app.schemas import categories as c
from app.services.category_classifier import CategoryClassifier, CategoryGuess
from app.services.finance_taxonomy import BY_SLUG, KEYWORD_RULES, SYSTEM_CATEGORIES, system_slug
from app.utils.finance_text import description_key

logger = logging.getLogger("lifeos.categorization")

LEARNED_CONFIDENCE = 0.95
RULE_CONFIDENCE = 0.85
LLM_MIN_CONFIDENCE = 0.7  # below this the user is asked instead of trusting the model
LLM_MAX_CONFIDENCE = 0.9  # a model suggestion is never presented as certain
MAX_USER_CATEGORIES = 100
Source = Literal["user", "learned", "rule", "llm"]


@dataclass(frozen=True)
class Choice:
    category: str
    subcategory: str | None
    source: Source
    confidence: float
    recognized: bool


@dataclass(frozen=True)
class Suggestion:
    category: str
    subcategory: str | None
    confidence: float
    source: Literal["learned", "rule", "llm"]


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def _contains_sequence(tokens: list[str], phrase: list[str]) -> bool:
    n = len(phrase)
    return any(tokens[i:i + n] == phrase for i in range(len(tokens) - n + 1))


class CategorizationService:
    def __init__(self, categories: CategoryRepository, rules: CategoryRuleRepository, transactions: TransactionRepository,
                 classifier: CategoryClassifier | None = None) -> None:
        self._categories = categories
        self._rules = rules
        self._transactions = transactions
        self._classifier = classifier

    # ------------------------------------------------------------------ resolving what the user typed
    async def resolve(self, user_id: ObjectId, text: str) -> tuple[str, bool]:
        """(slug, recognized). A built-in or user category becomes its canonical slug; anything else is kept exactly as the
        user typed it (normalized) and flagged unrecognized: the user's explicit words are never overridden or rejected."""
        norm = _norm(text)
        if (slug := system_slug(norm)):
            return slug, True
        wanted = slugify(norm)
        for mine in await self._categories.all(user_id):
            if mine.slug == wanted or _norm(mine.name) == norm:
                return mine.slug, True
        return norm, False

    async def find_subcategory(self, user_id: ObjectId, text: str) -> tuple[str, str] | None:
        """(parent category, subcategory slug) if `text` names a built-in or custom subcategory, else None."""
        norm = _norm(text)
        wanted = slugify(norm)
        for system in SYSTEM_CATEGORIES:
            for slug, name in system.subcategories:
                if norm == _norm(name) or wanted == slug:
                    return system.slug, slug
        for mine in await self._categories.all(user_id):
            if mine.parent_slug and (mine.slug == wanted or _norm(mine.name) == norm):
                return mine.parent_slug, mine.slug
        return None

    async def resolve_full(self, user_id: ObjectId, text: str) -> tuple[str, str | None, bool]:
        """(category, subcategory, recognized). A word that names a subcategory ('coffee') resolves to its parent category
        plus that subcategory; unknown words are kept as typed and flagged."""
        slug, recognized = await self.resolve(user_id, text)
        if recognized:
            return slug, None, True
        found = await self.find_subcategory(user_id, text)
        if found:
            return found[0], found[1], True
        return slug, None, False

    async def resolve_sub(self, user_id: ObjectId, category: str, text: str | None) -> str | None:
        if not text:
            return None
        norm = _norm(text)
        system = BY_SLUG.get(category)
        if system:
            for slug, name in system.subcategories:
                if norm in (slug, _norm(name)):
                    return slug
        wanted = slugify(norm)
        for mine in await self._categories.all(user_id):
            if mine.parent_slug == category and (mine.slug == wanted or _norm(mine.name) == norm):
                return mine.slug
        return norm

    # ------------------------------------------------------------------ choosing a category for a new transaction
    async def choose(self, user_id: ObjectId, *, kind: str, category: str | None, subcategory: str | None,
                     description: str | None) -> Choice:
        if category:
            slug, implied_sub, recognized = await self.resolve_full(user_id, category)
            sub = await self.resolve_sub(user_id, slug, subcategory) if subcategory else implied_sub
            return Choice(slug, sub, "user", 1.0, recognized)
        suggestion = await self.suggest(user_id, description_key(description), kind)
        if suggestion:
            return Choice(suggestion.category, suggestion.subcategory, suggestion.source, suggestion.confidence, True)
        options = await self.options(user_id, kind)
        shown = ", ".join(o.name for o in options[:8])
        raise AmbiguousCategoryError(
            f"I am not sure which category fits '{(description or '').strip()[:60]}'. Which one is it? Options include: {shown}.",
            details=[{"slug": o.slug, "name": o.name} for o in options])

    async def suggest(self, user_id: ObjectId, key: str, kind: str, *, allow_llm: bool = True) -> Suggestion | None:
        """Best category for a normalized description key, or None if nothing is confident enough. Never persists.
        `allow_llm=False` limits it to the user's learned rules and the built-in keyword rules (no model call)."""
        if not key:
            return None
        tokens = key.split()
        if (learned := await self._learned(user_id, tokens, kind)):
            return learned
        if (rule := self._keyword_rule(tokens, kind)):
            return rule
        return await self._llm_suggestion(user_id, key, kind) if allow_llm else None

    async def _learned(self, user_id: ObjectId, tokens: list[str], kind: str) -> Suggestion | None:
        matches = []
        for rule in await self._rules.all(user_id):
            phrase = rule.pattern_key.split()
            if phrase and _contains_sequence(tokens, phrase) and await self._allows(user_id, rule.category, kind):
                matches.append((len(rule.pattern_key), rule))
        if not matches:
            return None
        best = max(length for length, _ in matches)
        top = [r for length, r in matches if length == best]
        if len({r.category for r in top}) > 1:
            return None  # the user taught two different answers for equally specific patterns: do not guess
        return Suggestion(top[0].category, top[0].subcategory, LEARNED_CONFIDENCE, "learned")

    def _keyword_rule(self, tokens: list[str], kind: str) -> Suggestion | None:
        hits = [(len(k), k, v) for k, v in KEYWORD_RULES.items()
                if _contains_sequence(tokens, k.split()) and BY_SLUG[v[0]].kind in ("both", kind)]
        if not hits:
            return None
        best = max(length for length, _, _ in hits)
        top = {v for length, _, v in hits if length == best}
        if len({cat for cat, _ in top}) > 1:
            return None  # equally specific keywords point at different categories: ambiguous, not guessed
        category, sub = sorted(top, key=lambda v: (v[1] is None, v[1] or ""))[0]
        return Suggestion(category, sub, RULE_CONFIDENCE, "rule")

    async def _llm_suggestion(self, user_id: ObjectId, key: str, kind: str) -> Suggestion | None:
        if self._classifier is None:
            return None
        options = await self.options(user_id, kind)
        allowed = [(o.slug, o.name, await self._sub_slugs(user_id, o.slug)) for o in options]
        try:
            guess = await self._classifier.classify(key, kind, allowed)
        except Exception as exc:  # the LLM is optional: any failure just means "ask the user"
            logger.warning("category suggestion unavailable: %s", type(exc).__name__)
            return None
        if not isinstance(guess, CategoryGuess) or guess.category not in {a[0] for a in allowed}:
            return None  # an answer outside the closed list (including injected text) is ignored
        confidence = min(guess.confidence, LLM_MAX_CONFIDENCE)
        if confidence < LLM_MIN_CONFIDENCE:
            return None
        subs = next(a[2] for a in allowed if a[0] == guess.category)
        return Suggestion(guess.category, guess.subcategory if guess.subcategory in subs else None, confidence, "llm")

    async def _allows(self, user_id: ObjectId, slug: str, kind: str) -> bool:
        if slug in BY_SLUG:
            return BY_SLUG[slug].kind in ("both", kind)
        mine = await self._categories.get(user_id, slug)
        return bool(mine and mine.kind in ("both", kind))

    async def _sub_slugs(self, user_id: ObjectId, slug: str) -> list[str]:
        subs = [s for s, _ in BY_SLUG[slug].subcategories] if slug in BY_SLUG else []
        return subs + [m.slug for m in await self._categories.all(user_id) if m.parent_slug == slug]

    async def options(self, user_id: ObjectId, kind: str | None) -> list[c.SuggestionOption]:
        wanted = ("both", kind) if kind and kind != "both" else ("both", "expense", "income")
        out = [c.SuggestionOption(slug=s.slug, name=s.name) for s in SYSTEM_CATEGORIES if s.kind in wanted]
        out += [c.SuggestionOption(slug=m.slug, name=m.name) for m in await self._categories.all(user_id)
                if m.parent_slug is None and m.kind in wanted]
        return out

    async def suggestion_view(self, user_id: ObjectId, description: str, kind: str) -> c.SuggestionOut:
        found = await self.suggest(user_id, description_key(description), kind)
        if found:
            return c.SuggestionOut(category=found.category, subcategory=found.subcategory, confidence=found.confidence,
                                   source=found.source, needs_clarification=False)
        return c.SuggestionOut(needs_clarification=True, options=await self.options(user_id, kind))

    # ------------------------------------------------------------------ learning from corrections
    async def learn(self, user_id: ObjectId, key: str, category: str, subcategory: str | None) -> None:
        """Remember an explicit correction for FUTURE transactions. Historical transactions are never modified."""
        if not key or category == "other":
            return
        await self._rules.upsert(user_id, key, category, subcategory)
        audit("finance_category_rule_learned", user_id=str(user_id), category=category)

    async def list_rules(self, user_id: ObjectId) -> list[c.RuleItem]:
        return [c.RuleItem(id=str(r.id), pattern=r.pattern_key, category=r.category, subcategory=r.subcategory, hits=r.hits)
                for r in await self._rules.all(user_id)]

    async def delete_rule(self, user_id: ObjectId, rule_id: ObjectId) -> bool:
        return await self._rules.delete(user_id, rule_id)

    # ------------------------------------------------------------------ user-defined categories
    async def list_categories(self, user_id: ObjectId, kind: str | None = None) -> list[c.CategoryItem]:
        mine = await self._categories.all(user_id)
        keep = (lambda k: True) if not kind else (lambda k: k in ("both", kind))
        items = [c.CategoryItem(slug=s.slug, name=s.name, kind=s.kind, system=True,
                                subcategories=[c.SubcategoryItem(slug=sl, name=nm, system=True) for sl, nm in s.subcategories]
                                + [c.SubcategoryItem(slug=m.slug, name=m.name, system=False) for m in mine if m.parent_slug == s.slug])
                 for s in SYSTEM_CATEGORIES if keep(s.kind)]
        for m in mine:
            if m.parent_slug is None and keep(m.kind):
                items.append(c.CategoryItem(slug=m.slug, name=m.name, kind=m.kind, system=False, subcategories=[
                    c.SubcategoryItem(slug=x.slug, name=x.name, system=False) for x in mine if x.parent_slug == m.slug]))
        return items

    async def create_category(self, user_id: ObjectId, data: c.CategoryCreateIn) -> UserCategory:
        name = " ".join(data.name.split())
        slug = slugify(name)
        if not slug:
            raise ToolValidationError("A category name needs letters or numbers.")
        if slug in BY_SLUG or system_slug(name):
            raise ToolValidationError(f"'{name}' already exists as a built-in category.")
        mine = await self._categories.all(user_id)
        if len(mine) >= MAX_USER_CATEGORIES:
            raise ToolValidationError(f"You have reached the limit of {MAX_USER_CATEGORIES} custom categories.")
        parent_slug = None
        if data.parent:
            parent_slug, recognized = await self.resolve(user_id, data.parent)
            parent_user = next((m for m in mine if m.slug == parent_slug), None)
            if not recognized or (parent_slug not in BY_SLUG and (parent_user is None or parent_user.parent_slug is not None)):
                raise RecordNotFoundError(f"I couldn't find a top-level category called '{data.parent.strip()[:40]}'.")
        created = await self._categories.create(user_id, {"slug": slug, "name": name, "kind": data.kind, "parent_slug": parent_slug})
        if created is None:
            raise ToolValidationError(f"You already have a category called '{name}'.")
        audit("finance_category_created", user_id=str(user_id), slug=slug)
        return created

    async def rename_category(self, user_id: ObjectId, slug: str, name: str) -> UserCategory:
        if slug in BY_SLUG:
            raise ToolValidationError("Built-in categories can't be renamed.")
        renamed = await self._categories.rename(user_id, slug, " ".join(name.split()))
        if renamed is None:
            raise RecordNotFoundError("I couldn't find that category.")
        return renamed

    async def delete_category(self, user_id: ObjectId, slug: str) -> None:
        if slug in BY_SLUG:
            raise ToolValidationError("Built-in categories can't be deleted.")
        if await self._categories.get(user_id, slug) is None:
            raise RecordNotFoundError("I couldn't find that category.")
        if any(m.parent_slug == slug for m in await self._categories.all(user_id)):
            raise CategoryInUseError("This category has subcategories. Delete or move them first.")
        used = await self._transactions.count_using_category(user_id, slug)
        if used:
            raise CategoryInUseError(f"{used} transaction(s) still use this category. Recategorize them first.")
        await self._categories.delete(user_id, slug)
        await self._rules.delete_for_category(user_id, slug)
        audit("finance_category_deleted", user_id=str(user_id), slug=slug)

