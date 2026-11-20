"""LLM-backed intent classifier plus deterministic validation of its output."""
from typing import TypedDict

from langchain_core.messages import HumanMessage, SystemMessage

from app.prompts.intent_prompt import INTENT_SYSTEM_PROMPT, INTENT_USER_TEMPLATE
from app.schemas.intent import INTENT_TO_AGENT, Intent, IntentResult
from app.services.llm_service import LLMProvider

LOW_CONFIDENCE_THRESHOLD = 0.35
MAX_CLASSIFIER_HISTORY_CHARS = 500  # per history message shown to the classifier


class ContextMessage(TypedDict):
    role: str  # "user" | "assistant"
    content: str


def format_history(history: list[ContextMessage]) -> str:
    if not history:
        return "(no earlier messages)"
    lines = []
    for item in history:
        content = item["content"]
        if len(content) > MAX_CLASSIFIER_HISTORY_CHARS:
            content = content[:MAX_CLASSIFIER_HISTORY_CHARS] + "..."
        lines.append(f"{item['role']}: {content}")
    return "\n".join(lines)


def validate_intent_result(result: IntentResult) -> IntentResult:
    """Make the model output internally consistent. The LLM can never choose agent names:
    they are always derived from the validated intents."""
    result = result.model_copy(deep=True)
    result.target_agents = [INTENT_TO_AGENT[i] for i in result.intents]
    # A low-confidence guess about a non-trivial request is treated as uncertainty, not as a hard routing.
    if (result.confidence < LOW_CONFIDENCE_THRESHOLD and not result.requires_clarification
            and result.primary_intent is not Intent.GENERAL):
        result.requires_clarification = True
    if not result.requires_clarification:
        result.clarification_question = None
    elif result.clarification_question is not None and not result.clarification_question.strip():
        result.clarification_question = None
    return result


class IntentClassifier:
    def __init__(self, llm: LLMProvider) -> None:
        self._llm = llm

    async def classify(self, message: str, history: list[ContextMessage], summary: str | None,
                       user_context: dict) -> IntentResult:
        user_block = "\n".join(f"{k}: {v}" for k, v in user_context.items()) or "(none)"
        prompt = INTENT_USER_TEMPLATE.format(user_context=user_block, summary=summary or "(none)",
                                             history=format_history(history), message=message)
        raw = await self._llm.structured(IntentResult, [SystemMessage(content=INTENT_SYSTEM_PROMPT),
                                                        HumanMessage(content=prompt)])
        return validate_intent_result(raw)
