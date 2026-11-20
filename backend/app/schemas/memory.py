from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, field_validator, model_validator

from app.models.memory import Memory
from app.schemas.planner import Ref, _lower

Category = Annotated[Literal["preference", "fact", "goal", "relationship", "other"], BeforeValidator(_lower)]
Topic = Annotated[str, Field(min_length=1, max_length=60), AfterValidator(lambda v: " ".join(v.lower().split()))]


class MemorySaveIn(BaseModel):
    content: str = Field(min_length=3, max_length=500, description="The fact or preference, in the user's own meaning")
    category: Category = "other"
    topic: Topic | None = Field(default=None, description="Short subject key, e.g. 'learning time' or 'diet'")

    @field_validator("content")
    @classmethod
    def _clean(cls, value: str) -> str:
        return " ".join(value.split())


class MemoryPatch(BaseModel):
    content: str | None = Field(default=None, min_length=3, max_length=500)
    category: Category | None = None
    topic: Topic | None = None

    @model_validator(mode="after")
    def _something_changes(self):
        if all(v is None for v in (self.content, self.category, self.topic)):
            raise ValueError("nothing to update")
        return self


class MemoryUpdateIn(MemoryPatch):
    memory: Ref


class MemoryRefIn(BaseModel):
    memory: Ref


class MemoryRetrieveIn(BaseModel):
    query: str = Field(min_length=1, max_length=200, description="What the memories should be relevant to")
    limit: int = Field(default=5, ge=1, le=20)


class MemorySearchIn(BaseModel):
    query: str | None = Field(default=None, max_length=200)
    category: Category | None = None
    limit: int = Field(default=20, ge=1, le=50)


class MemoryItem(BaseModel):
    id: str
    content: str
    category: str
    topic: str | None = None
    saved_at: datetime
    source: str  # where it came from: "chat" | "api"

    @classmethod
    def from_model(cls, m: Memory) -> "MemoryItem":
        return cls(id=str(m.id), content=m.content, category=m.category, topic=m.topic, saved_at=m.created_at,
                   source="chat" if m.source.get("type") == "agent" else "api")


class MemorySavedOut(BaseModel):
    item: MemoryItem
    already_saved: bool = False  # an identical memory existed: nothing new was stored


class MemoryListOut(BaseModel):
    items: list[MemoryItem]
    total: int


class MemoryDeletedOut(BaseModel):
    id: str
    content: str
