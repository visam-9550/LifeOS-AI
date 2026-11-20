"""LLM-backed generation of roadmaps and quizzes. Output is validated by schema and always stored as origin="generated"."""
from langchain_core.messages import HumanMessage, SystemMessage

from app.prompts.learning_prompt import (QUIZ_SYSTEM_PROMPT, QUIZ_USER_TEMPLATE, ROADMAP_SYSTEM_PROMPT,
                                         ROADMAP_USER_TEMPLATE)
from app.schemas.learning import QuizDraft, RoadmapDraft
from app.services.llm_service import LLMProvider


class LearningContentGenerator:
    def __init__(self, llm: LLMProvider) -> None:
        self._llm = llm

    async def roadmap(self, *, topic: str, level: str | None, hours_per_week: int | None, target_date: str | None) -> RoadmapDraft:
        prompt = ROADMAP_USER_TEMPLATE.format(topic=topic, level=level or "beginner",
                                              hours_per_week=hours_per_week or "unspecified", target_date=target_date or "none")
        return await self._llm.structured(RoadmapDraft, [SystemMessage(content=ROADMAP_SYSTEM_PROMPT), HumanMessage(content=prompt)])

    async def quiz(self, *, topic: str, focus: str | None, milestones: list[str], count: int) -> QuizDraft:
        prompt = QUIZ_USER_TEMPLATE.format(topic=topic, focus=focus or "general understanding", count=count,
                                           milestones="\n".join(f"- {m}" for m in milestones) or "(none yet)")
        return await self._llm.structured(QuizDraft, [SystemMessage(content=QUIZ_SYSTEM_PROMPT), HumanMessage(content=prompt)])
