"""Generates the user-facing reply (and clarification questions / conversation titles)."""
from collections.abc import AsyncIterator

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from app.agents.registry import AGENT_REGISTRY
from app.agents.supervisor.intent_classifier import ContextMessage
from app.prompts.system_prompt import (ASSISTANT_SYSTEM_PROMPT, CLARIFICATION_PROMPT, HANDOFF_CONTEXT_TEMPLATE)
from app.schemas.intent import Intent, IntentResult
from app.services.llm_service import LLMProvider


def history_to_messages(history: list[ContextMessage]) -> list[BaseMessage]:
    return [HumanMessage(content=m["content"]) if m["role"] == "user" else AIMessage(content=m["content"])
            for m in history]


class ResponseGenerator:
    def __init__(self, llm: LLMProvider) -> None:
        self._llm = llm

    def build_messages(self, *, message: str, history: list[ContextMessage], summary: str | None,
                       user_context: dict, intent: IntentResult, handoff: bool,
                       connected: dict[str, bool] | None = None) -> list[BaseMessage]:
        system = ASSISTANT_SYSTEM_PROMPT
        if user_context.get("first_name"):
            system += f"\n\nThe user's first name is {user_context['first_name']}. Current UTC time: {user_context.get('now_utc')}."
        if summary:
            system += f"\n\nSummary of earlier conversation (older than the messages below):\n{summary}"
        specialists = [AGENT_REGISTRY[i].display_name for i in intent.intents if i is not Intent.GENERAL]
        system += "\n\n" + HANDOFF_CONTEXT_TEMPLATE.format(
            intents=", ".join(i.value for i in intent.intents),
            agents=", ".join(specialists) or "none (answer directly)",
            summary=intent.execution_summary,
            mode="action request" if intent.requires_action else "information request")
        if connected:
            live = [k for k, v in connected.items() if v]
            down = [k for k, v in connected.items() if not v]
            system += "\n\nSPECIALIST CONNECTIVITY (authoritative, overrides any earlier statement): " + (
                f"connected and able to act: {', '.join(live)}. " if live else "") + (
                f"not connected: {', '.join(down)}." if down else "")
        if handoff:
            system += ("\nThis is a specialist request. Do not claim any action was performed; explain what you understood "
                       "and how the specialist will help once connected.")
        return [SystemMessage(content=system), *history_to_messages(history), HumanMessage(content=message)]

    def stream_response(self, messages: list[BaseMessage]) -> AsyncIterator[str]:
        return self._llm.stream(messages)

    async def clarification_question(self, intent: IntentResult) -> str:
        if intent.clarification_question:
            return intent.clarification_question
        prompt = CLARIFICATION_PROMPT.format(summary=intent.execution_summary, reason=intent.intent_reason)
        return await self._llm.complete([HumanMessage(content=prompt)])
