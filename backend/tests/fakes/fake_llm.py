"""Scripted LLM test double implementing the LLMProvider protocol.

It uses simple keyword rules so the PIPELINE (graph routing, persistence, API shape, context passing)
can be tested deterministically offline. It says nothing about real model quality: real intent
accuracy must be measured with `evals/run_intent_eval.py` against a configured provider.
"""
import re
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from app.core.errors import InvalidLLMOutputError, LLMProviderError, LLMTimeoutError
from app.schemas.execution import PlanDraft
from app.schemas.intent import INTENT_TO_AGENT, ExtractedEntity, Intent, IntentResult


def _current_message(messages: list[BaseMessage]) -> str:
    text = " ".join(str(m.content) for m in messages if isinstance(m, HumanMessage))
    found = re.search(r"<current_message>\n(.*?)\n</current_message>", text, re.S)
    return found.group(1) if found else text


def _history_block(messages: list[BaseMessage]) -> str:
    text = " ".join(str(m.content) for m in messages if isinstance(m, HumanMessage))
    found = re.search(r"<conversation_history>\n(.*?)\n</conversation_history>", text, re.S)
    return found.group(1) if found else ""


def make_intent(intents: list[Intent], reason: str, *, confidence: float = 0.9, action: bool = False,
                clarify: str | None = None, entities: list[tuple[str, str]] | None = None) -> IntentResult:
    return IntentResult(
        primary_intent=intents[0], intents=intents, target_agents=[INTENT_TO_AGENT[i] for i in intents],
        intent_reason=reason, confidence=confidence, requires_action=action, requires_clarification=clarify is not None,
        clarification_question=clarify, extracted_entities=[ExtractedEntity(name=n, value=v) for n, v in entities or []],
        execution_summary=f"Handle: {', '.join(i.value for i in intents)}")


_PATTERNS = {
    Intent.FINANCE: r"spent|spend|expens|budget|₹|\brs\.? ?\d",
    Intent.LEARNING: r"\blearn|\bstud(?:y|ying)|roadmap|\bcourse",
    Intent.PLANNER: r"remind|\bplan\b|tomorrow|schedule|todo|\bhours?\b",
}
_REASONS = {Intent.GENERAL: "The user is requesting an explanation, not a personal task.",
            Intent.FINANCE: "The message concerns the user's personal expenses.",
            Intent.PLANNER: "The user is asking to plan, remind or schedule something.",
            Intent.LEARNING: "The user wants to learn or study a topic."}


def keyword_classifier(message: str, history: str) -> IntentResult:
    m = message.lower().strip()
    if m in {"add that", "do it"} and "(no earlier messages)" in history:
        return make_intent([Intent.PLANNER], "The request refers to something that is not specified.", confidence=0.4,
                           action=True, clarify="What would you like me to add?")
    hits = sorted((found.start(), intent) for intent, pat in _PATTERNS.items() if (found := re.search(pat, m)))
    intents = [intent for _, intent in hits] or [Intent.GENERAL]
    entities: list[tuple[str, str]] = []
    amount = re.search(r"(?:₹|rs\.? ?)(\d+)", m)
    if amount:
        entities.append(("amount", amount.group(1)))
    if Intent.LEARNING in intents and "python" in history.lower() and re.search(r"\bit\b", m):
        entities.append(("topic", "Python"))  # reference resolved from history
    action = intents != [Intent.GENERAL] and not m.startswith("how much")
    return make_intent(intents, _REASONS[intents[0]], action=action, entities=entities)


class ScriptedLLM:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.reply = "Here is my answer."
        self.fail_structured: Exception | None = None
        self.fail_stream: Exception | None = None
        self.fail_complete: Exception | None = None
        self.invalid_structured_calls = 0  # raise InvalidLLMOutputError for the next N structured calls
        self.title = "Understanding Test Topics"
        self.tutor_reply = "Here is an explanation."  # what the tutor "says" (prompts that contain a HINT POLICY)
        self.insight_explanation = ""  # what the model "writes" when asked to explain a financial insight (tests set this)
        self.classifier = keyword_classifier
        self.plan_draft: PlanDraft | None = None  # Module 2: what the planner LLM "proposes" (tests set this)
        # Module 2: content the LLM "generates" for a given output schema (an Exception instance is raised instead).
        self.generated: dict[type, Any] = {}

    async def structured(self, schema, messages):
        if schema is PlanDraft:  # recorded separately so intent-prompt assertions are unaffected
            self.calls.append({"kind": "plan", "messages": messages})
            if self.fail_structured:
                raise self.fail_structured
            return self.plan_draft or PlanDraft(steps=[])
        if schema in self.generated:
            self.calls.append({"kind": "generate", "messages": messages})
            result = self.generated[schema]
            if callable(result) and not isinstance(result, Exception):  # a test can answer differently per call (for example on a retry)
                result = result(messages)
            if isinstance(result, Exception):
                raise result
            return result
        self.calls.append({"kind": "structured", "messages": messages})
        if self.fail_structured:
            raise self.fail_structured
        if self.invalid_structured_calls > 0:
            self.invalid_structured_calls -= 1
            raise InvalidLLMOutputError()
        return self.classifier(_current_message(messages), _history_block(messages))

    async def complete(self, messages):
        self.calls.append({"kind": "complete", "messages": messages})
        if self.fail_complete:
            raise self.fail_complete
        text = " ".join(str(m.content) for m in messages)
        if "HINT POLICY" in text:  # Module 4: tutor turn
            return self.tutor_reply
        if "<facts>" in text:  # Module 3: insight explanation request (the prompt wraps the computed facts in <facts> tags)
            return self.insight_explanation
        # Keyed on the current prompt wording in app/prompts/system_prompt.py (TITLE_PROMPT / SUMMARY_PROMPT).
        if "concise title" in text:
            return self.title
        if "Summarize the conversation so another assistant" in text:
            return "Summary: the user is learning Python."
        return "Could you share a few more details?"

    async def stream(self, messages):
        self.calls.append({"kind": "stream", "messages": messages})
        if self.fail_stream:
            raise self.fail_stream
        words = self.reply.split(" ")
        for i, word in enumerate(words):
            yield word + (" " if i < len(words) - 1 else "")

    def streamed_system_prompt(self) -> str:
        call = next(c for c in reversed(self.calls) if c["kind"] == "stream")
        return next(m.content for m in call["messages"] if isinstance(m, SystemMessage))

    def last_stream_messages(self) -> list[BaseMessage]:
        return next(c for c in reversed(self.calls) if c["kind"] == "stream")["messages"]


__all__ = ["ScriptedLLM", "make_intent", "keyword_classifier", "LLMProviderError", "LLMTimeoutError"]
