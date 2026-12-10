"""Shopping agent: the shopping list, and product search results taken from live web sources."""
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field, field_validator

Ref = Annotated[str, Field(min_length=1, max_length=200, description="Item id, or words from its name")]


def _blank_none(v):
    return None if isinstance(v, str) and not v.strip() else v


class ItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=200, description="The product as the user named it")
    quantity: int = Field(default=1, ge=1, le=999)
    notes: Annotated[str | None, BeforeValidator(_blank_none)] = Field(default=None, max_length=500,
                                                                     description="Details the user gave: brand, size, colour, budget")
    url: Annotated[str | None, BeforeValidator(_blank_none)] = Field(default=None, max_length=1000)
    price: Annotated[str | None, BeforeValidator(_blank_none)] = Field(default=None, max_length=60, description="A price the user or a source gave")

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("name the item")
        return v

    @field_validator("url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        if v and not v.startswith(("http://", "https://")):
            raise ValueError("a link must start with http:// or https://")
        return v


class ItemsIn(BaseModel):
    items: Annotated[list[str], BeforeValidator(lambda v: [p.strip() for p in v.replace("\n", ";").split(";") if p.strip()] if isinstance(v, str) else v),
                     Field(min_length=1, max_length=20, description="Things to add, separated by ';' (e.g. 'milk; 2 dozen eggs; wireless mouse')")]
    notes: Annotated[str | None, BeforeValidator(_blank_none)] = Field(default=None, max_length=500)


class ItemPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    quantity: int | None = Field(default=None, ge=1, le=999)
    notes: str | None = Field(default=None, max_length=500)
    status: Literal["open", "bought"] | None = None
    price: str | None = Field(default=None, max_length=60)


class ItemRefIn(BaseModel):
    item: Ref


class ListIn(BaseModel):
    status: Literal["open", "bought", "all"] = "open"


class ItemOut(BaseModel):
    id: str
    name: str
    quantity: int
    notes: str | None = None
    url: str | None = None
    price: str | None = None
    status: Literal["open", "bought"]
    created_at: datetime
    bought_at: datetime | None = None


class ItemListOut(BaseModel):
    items: list[ItemOut]
    open: int
    bought: int


class AddedOut(BaseModel):
    added: list[ItemOut]
    already: list[str] = []  # names that were already on the list (not added twice)


class RemovedOut(BaseModel):
    id: str
    name: str


# ---------------------------------------------------------------- product search
class ProductSearchIn(BaseModel):
    query: str = Field(min_length=2, max_length=300, description="What the user wants, in their words (e.g. 'running shoes for flat feet')")
    max_price: Annotated[str | None, BeforeValidator(_blank_none)] = Field(default=None, max_length=40,
                                                                         description="Budget the user stated, with currency (e.g. 'Rs 3000')")
    must_have: Annotated[str | None, BeforeValidator(_blank_none)] = Field(default=None, max_length=300, description="Features the user asked for")


class ProductOut(BaseModel):
    name: str
    price: str | None = None  # only when a source states it; otherwise None ("price not shown")
    why: str = ""  # what makes it fit the request, from the sources
    specs: list[str] = []
    source_n: int | None = None
    url: str | None = None
    source: str | None = None


class ProductSearchOut(BaseModel):
    query: str
    products: list[ProductOut]
    sources: list[dict] = []  # {"n", "title", "url", "domain"}
    notes: list[str] = []


class ProductDraft(BaseModel):
    name: str = Field(max_length=200)
    price: str | None = Field(default=None, max_length=60, description="Exactly as a source states it; null if no source gives a price")
    why: str = Field(default="", max_length=400)
    specs: list[str] = Field(default_factory=list)
    source: int | None = Field(default=None, description="The [n] of the source this product comes from")

    @field_validator("specs", mode="before")
    @classmethod
    def _specs(cls, v):
        return [str(x)[:120] for x in v][:5] if isinstance(v, list) else []


class ProductsDraft(BaseModel):
    products: list[ProductDraft] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

    @field_validator("products", mode="before")
    @classmethod
    def _cap(cls, v):
        return v[:8] if isinstance(v, list) else v

    @field_validator("notes", mode="before")
    @classmethod
    def _notes(cls, v):
        return [str(x)[:300] for x in v][:3] if isinstance(v, list) else []
