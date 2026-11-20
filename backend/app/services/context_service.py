"""Short-term conversation context: recent window + token budget + rolling summary.

This is NOT long-term memory (a separate module). It only decides which messages of the CURRENT
conversation are sent to the model.

Prioritization: newest messages are most valuable, so the window is filled newest-first until either
`history_max_messages` or `history_token_budget` is hit (the latest message is always kept). Anything
older that did not fit is compressed into a cached rolling summary.
"""
import logging
from dataclasses import dataclass

from bson import ObjectId
from langchain_core.messages import HumanMessage

from app.agents.supervisor.intent_classifier import ContextMessage
from app.core.config import Settings
from app.models.message import Message
from app.prompts.system_prompt import SUMMARY_PROMPT
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.message_repository import MessageRepository
from app.services.llm_service import LLMProvider
from app.utils.tokens import estimate_tokens

logger = logging.getLogger("lifeos.context")
MAX_CHARS_PER_MESSAGE = 6000
SUMMARY_BATCH = 40


@dataclass
class ConversationContext:
    history: list[ContextMessage]
    summary: str | None


def select_within_budget(messages: list[Message], max_messages: int, token_budget: int) -> list[Message]:
    selected: list[Message] = []
    used = 0
    for message in reversed(messages[-max_messages:]):  # newest first
        cost = estimate_tokens(message.content[:MAX_CHARS_PER_MESSAGE])
        if selected and used + cost > token_budget:
            break
        selected.append(message)
        used += cost
    selected.reverse()
    return selected


class ContextService:
    def __init__(self, settings: Settings, messages: MessageRepository, conversations: ConversationRepository,
                 llm: LLMProvider) -> None:
        self._settings = settings
        self._messages = messages
        self._conversations = conversations
        self._llm = llm

    async def load(self, user_id: ObjectId, conversation_id: ObjectId, exclude_message_id: ObjectId | None) -> ConversationContext:
        recent = await self._messages.recent(user_id, conversation_id, self._settings.history_max_messages,
                                             exclude_id=exclude_message_id)
        selected = select_within_budget(recent, self._settings.history_max_messages, self._settings.history_token_budget)
        history: list[ContextMessage] = [{"role": m.role, "content": m.content[:MAX_CHARS_PER_MESSAGE]} for m in selected]
        summary = await self._summary_for(user_id, conversation_id, selected[0].id) if selected else None
        return ConversationContext(history=history, summary=summary)

    async def _summary_for(self, user_id: ObjectId, conversation_id: ObjectId, oldest_kept: ObjectId) -> str | None:
        """Summary of everything before the oldest message still in the window (cached on the conversation)."""
        if not self._settings.context_summarization_enabled:
            return None
        conversation = await self._conversations.get(user_id, conversation_id)
        if not conversation:
            return None
        gap = await self._messages.between(user_id, conversation_id, after=conversation.summary_up_to,
                                           before=oldest_kept, limit=SUMMARY_BATCH)
        if not gap:
            return conversation.summary
        transcript = "\n".join(f"{m.role}: {m.content[:800]}" for m in gap)
        previous = f"Earlier summary:\n{conversation.summary}\n" if conversation.summary else ""
        try:
            summary = await self._llm.complete([HumanMessage(content=SUMMARY_PROMPT.format(previous=previous, messages=transcript))])
        except Exception as exc:  # summarization is best-effort; never block the reply
            logger.warning("summarization failed: %s", type(exc).__name__)
            return conversation.summary
        await self._conversations.set_summary(user_id, conversation_id, summary, gap[-1].id)
        return summary
