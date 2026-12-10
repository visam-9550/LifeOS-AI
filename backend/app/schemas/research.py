"""Research agent: tool inputs, saved reports, and the drafts the model fills in (lenient: over-long lists are cut, never rejected)."""
import json
import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

Depth = Literal["quick", "standard", "deep"]
Kind = Literal["research", "comparison", "page"]


def _clip_list(limit: int, item_chars: int = 2000):
    def clip(value: Any) -> Any:
        if isinstance(value, list):
            return [v[:item_chars] if isinstance(v, str) else v for v in value][:limit]
        return value
    return clip


# ---------------------------------------------------------------- tool / API inputs
class ResearchIn(BaseModel):
    question: str = Field(min_length=3, max_length=600, description="The research question in the user's own words")
    depth: Depth = Field(default="standard", description="quick = one search, a short answer; standard = a few searches, a report; "
                                                         "deep = many searches, a detailed report. Use deep only when the user asks for depth")
    recency_days: int | None = Field(default=None, ge=1, le=3650, description="Only when the user asks for recent/latest/news: how many days back")

    @field_validator("question")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 3:
            raise ValueError("the question is too short")
        return v


class CompareIn(BaseModel):
    options: list[str] = Field(min_length=2, max_length=6, description="REQUIRED. The things to compare as the user named them, comma-separated, e.g. 'Kindle Paperwhite, Kobo Clara BW'")
    criteria: list[str] = Field(default_factory=list, max_length=8, description="Comma-separated things to compare them on, only if the user said (e.g. 'price, battery life'); otherwise leave out")
    context: str | None = Field(default=None, max_length=300, description="What the comparison is for, e.g. 'for programming, under Rs 90,000'")

    @field_validator("options", "criteria", mode="before")
    @classmethod
    def _split(cls, v: Any) -> Any:
        """The planner sends lists as one string: '["A", "B"]', 'A, B', 'A vs B' or one per line."""
        if isinstance(v, str):
            text = v.strip()
            if text.startswith("["):
                try:
                    parsed = json.loads(text)
                    if isinstance(parsed, list):
                        return [str(x) for x in parsed]
                except ValueError:
                    pass
            parts = re.split(r"[,;\n]|\s+(?:vs\.?|versus)\s+", text, flags=re.I)
            return [p.strip(" '\"") for p in parts if p.strip(" '\"")]
        return v

    @field_validator("options", "criteria")
    @classmethod
    def _clean(cls, v: list[str]) -> list[str]:
        out = []
        for x in v:
            x = " ".join(str(x).split())[:120]
            if x and x.lower() not in {o.lower() for o in out}:
                out.append(x)
        return out

    @field_validator("options")
    @classmethod
    def _two(cls, v: list[str]) -> list[str]:
        if len(v) < 2:
            raise ValueError("name at least two different things to compare")
        return v


class WebSearchIn(BaseModel):
    query: str = Field(min_length=2, max_length=400)
    recency_days: int | None = Field(default=None, ge=1, le=3650)


class ReadPageIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000, description="The http(s) link the user gave, exactly")
    question: str | None = Field(default=None, max_length=400, description="What the user wants from the page, if they said")


class ReportRefIn(BaseModel):
    report: str = Field(min_length=1, max_length=200, description="A saved report's id, or words from its title or question")


class ReportListIn(BaseModel):
    query: str | None = Field(default=None, max_length=200, description="Words to filter saved reports by; empty lists the latest")
    limit: int = Field(default=10, ge=1, le=50)


# ---------------------------------------------------------------- outputs
class SourceOut(BaseModel):
    n: int
    url: str
    title: str
    domain: str
    snippet: str = ""
    published: str | None = None
    cited: bool = False


class SectionOut(BaseModel):
    heading: str
    body: str


class ComparisonOut(BaseModel):
    criteria: list[str]
    rows: list[dict[str, Any]]  # {"option": str, "cells": [str, ...]} cells line up with criteria
    verdict: str = ""


class ReportOut(BaseModel):
    id: str
    kind: Kind
    question: str
    title: str
    summary: str
    key_points: list[str] = []
    sections: list[SectionOut] = []
    comparison: ComparisonOut | None = None
    caveats: list[str] = []
    follow_ups: list[str] = []
    sources: list[SourceOut] = []
    queries: list[str] = []
    depth: str = "standard"
    provider: str = ""
    searches_failed: int = 0
    created_at: datetime


class ReportSummaryOut(BaseModel):
    id: str
    kind: Kind
    title: str
    question: str
    summary: str
    sources: int
    created_at: datetime


class ReportListOut(BaseModel):
    items: list[ReportSummaryOut]
    total: int


class ReportDeletedOut(BaseModel):
    id: str
    title: str


class WebSearchHitOut(BaseModel):
    n: int
    url: str
    title: str
    domain: str
    snippet: str = ""


class WebSearchOut(BaseModel):
    query: str
    findings: str
    results: list[WebSearchHitOut]
    provider: str


class ResearchStatusOut(BaseModel):
    available: bool
    provider: str | None
    note: str


# ---------------------------------------------------------------- model drafts (untrusted, lenient)
class QueryPlan(BaseModel):
    queries: list[str] = Field(description="Distinct web search queries that together answer the question")
    recency_days: int | None = Field(default=None, description="Days back to search, only if the question is about recent events")

    @field_validator("queries", mode="before")
    @classmethod
    def _q(cls, v): return _clip_list(8, 200)(v)


class SectionDraft(BaseModel):
    heading: str = Field(max_length=200)
    body: str = Field(max_length=6000, description="Markdown paragraphs or bullets; every factual sentence ends with citations like [2] or [1][3]")


class ReportDraft(BaseModel):
    title: str = Field(max_length=200)
    summary: str = Field(max_length=2000, description="2-4 sentences that directly answer the question, with citations")
    key_points: list[str] = Field(default_factory=list, description="3-7 short findings, each with citations")
    sections: list[SectionDraft] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list, description="Gaps, disagreements between sources, or outdated information")
    follow_ups: list[str] = Field(default_factory=list, description="2-3 useful next questions the user could ask")

    @field_validator("key_points", mode="before")
    @classmethod
    def _kp(cls, v): return _clip_list(8, 600)(v)

    @field_validator("sections", mode="before")
    @classmethod
    def _sec(cls, v): return v[:7] if isinstance(v, list) else v

    @field_validator("caveats", "follow_ups", mode="before")
    @classmethod
    def _misc(cls, v): return _clip_list(4, 400)(v)

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v): return v[:200] if isinstance(v, str) else v

    @field_validator("summary", mode="before")
    @classmethod
    def _summary(cls, v): return v[:2000] if isinstance(v, str) else v


class ComparisonRowDraft(BaseModel):
    option: str = Field(max_length=200)
    cells: list[str] = Field(description="One short value per criterion, same order as criteria, with citations; 'Not found' if the sources don't say")

    @field_validator("cells", mode="before")
    @classmethod
    def _cells(cls, v): return _clip_list(10, 400)(v)


class ComparisonDraft(BaseModel):
    title: str = Field(max_length=200)
    summary: str = Field(max_length=2000)
    criteria: list[str]
    rows: list[ComparisonRowDraft]
    verdict: str = Field(default="", max_length=1500, description="Which option fits which need, with citations; no option is 'best' for everyone")
    caveats: list[str] = Field(default_factory=list)
    follow_ups: list[str] = Field(default_factory=list)

    @field_validator("criteria", mode="before")
    @classmethod
    def _crit(cls, v): return _clip_list(8, 80)(v)

    @field_validator("caveats", "follow_ups", mode="before")
    @classmethod
    def _misc(cls, v): return _clip_list(4, 400)(v)

    @field_validator("title", "summary", "verdict", mode="before")
    @classmethod
    def _text(cls, v): return v[:1500] if isinstance(v, str) else v
