"""LLM-assisted category suggestion. It only ever sees a cleaned, letters-only description (no amounts, dates, account
numbers or the full statement), and its answer is validated against a closed list by the caller."""
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.prompts.finance_prompt import CATEGORY_SYSTEM_PROMPT, CATEGORY_USER_TEMPLATE
from app.services.llm_service import LLMProvider


class CategoryGuess(BaseModel):
    category: str = Field(max_length=60)
    subcategory: str | None = Field(default=None, max_length=60)
    confidence: float = Field(ge=0.0, le=1.0)


class CategoryClassifier:
    def __init__(self, llm: LLMProvider) -> None:
        self._llm = llm

    async def classify(self, key: str, kind: str, allowed: list[tuple[str, str, list[str]]]) -> CategoryGuess:
        """`key` is the normalized description key. `allowed` is [(slug, name, [subcategory slugs])]."""
        listing = "\n".join(f"- {slug}: {name}" + (f"; subcategories: {', '.join(subs)}" if subs else "")
                            for slug, name, subs in allowed)
        prompt = CATEGORY_USER_TEMPLATE.format(kind=kind, allowed=listing, description=key[:100])
        return await self._llm.structured(CategoryGuess, [SystemMessage(content=CATEGORY_SYSTEM_PROMPT),
                                                          HumanMessage(content=prompt)])
