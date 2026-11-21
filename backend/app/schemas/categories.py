from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field

from app.schemas.planner import _lower

Kind = Annotated[Literal["expense", "income", "both"], BeforeValidator(_lower)]


class CategoryCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=40, description="Display name, e.g. 'Pet care'")
    kind: Kind = "expense"
    parent: str | None = Field(default=None, max_length=60, description="Slug or name of the top-level category (makes this a subcategory)")


class CategoryRenameIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)


class CategoryListIn(BaseModel):
    kind: Kind | None = None


class SubcategoryItem(BaseModel):
    slug: str
    name: str
    system: bool


class CategoryItem(BaseModel):
    slug: str
    name: str
    kind: Literal["expense", "income", "both"]
    parent_slug: str | None = None
    system: bool  # built-in categories cannot be edited or deleted
    subcategories: list[SubcategoryItem] = Field(default_factory=list)


class CategoryListOut(BaseModel):
    items: list[CategoryItem]


class SuggestionOption(BaseModel):
    slug: str
    name: str


class SuggestionOut(BaseModel):
    """What the categorizer would do for a description. Nothing is saved by asking."""
    category: str | None = None
    subcategory: str | None = None
    confidence: float | None = None
    source: Literal["learned", "rule", "llm"] | None = None
    needs_clarification: bool
    options: list[SuggestionOption] = Field(default_factory=list)  # offered when the user has to choose


class RuleItem(BaseModel):
    id: str
    pattern: str
    category: str
    subcategory: str | None = None
    hits: int


class RuleListOut(BaseModel):
    items: list[RuleItem]
