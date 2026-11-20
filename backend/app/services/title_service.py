"""Asynchronous conversation titling: never delays the first response and never fails a request."""
import asyncio
import logging

from bson import ObjectId
from langchain_core.messages import HumanMessage

from app.prompts.system_prompt import TITLE_PROMPT
from app.repositories.conversation_repository import ConversationRepository
from app.services.llm_service import LLMProvider

logger = logging.getLogger("lifeos.title")
MAX_TITLE_CHARS = 80


def clean_title(raw: str) -> str:
    title = " ".join(raw.strip().strip("\"'`*# ").split()).rstrip(".!?:;,")
    return title[:MAX_TITLE_CHARS].strip()


class TitleService:
    def __init__(self, llm: LLMProvider, conversations: ConversationRepository) -> None:
        self._llm = llm
        self._conversations = conversations
        self._tasks: set[asyncio.Task] = set()  # strong refs so tasks are not garbage-collected mid-flight

    def schedule(self, user_id: ObjectId, conversation_id: ObjectId, first_message: str) -> None:
        task = asyncio.create_task(self._generate(user_id, conversation_id, first_message))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _generate(self, user_id: ObjectId, conversation_id: ObjectId, message: str) -> None:
        try:
            raw = await self._llm.complete([HumanMessage(content=TITLE_PROMPT.format(message=message[:1000]))])
            title = clean_title(raw)
            if title:
                await self._conversations.set_generated_title(user_id, conversation_id, title)
        except Exception as exc:  # optional feature: the placeholder title simply stays
            logger.warning("title generation failed: %s", type(exc).__name__)

    async def drain(self) -> None:
        """Await in-flight title tasks (tests and graceful shutdown)."""
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
