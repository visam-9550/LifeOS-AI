from datetime import datetime, timezone
from typing import TypedDict

from bson import ObjectId
from fastapi import HTTPException, status
from langgraph.graph import END, StateGraph
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from app.core.config import get_settings
from app.schemas.assistant import Agent, AssistantResponse, IntentResult


class AssistantState(TypedDict, total=False):
    user_message: str
    history: list[dict]
    intent: IntentResult
    response: str


SYSTEM_PROMPT = """You are LifeOS AI, a helpful personal assistant.
Answer the user's request using the supplied conversation context. Do not claim
to have executed specialist-agent actions; specialist handoffs are only prepared
in this module. Keep answers concise and useful."""


class AssistantService:
    def __init__(self) -> None:
        settings = get_settings()
        if not settings.openai_api_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={"code": "llm_not_configured", "message": "Configure OPENAI_API_KEY to use the assistant."},
            )
        self.model = ChatOpenAI(model=settings.openai_model, api_key=settings.openai_api_key)

    async def classify(self, message: str, history: list[dict]) -> IntentResult:
        classifier = self.model.with_structured_output(IntentResult)
        context = "\n".join(f"{item['role']}: {item['content']}" for item in history[-20:])
        prompt = (
            "Classify the current request into one or more supported intents. "
            "Use only observable evidence; do not reveal chain-of-thought. "
            f"Conversation context:\n{context}\n\nCurrent request: {message}"
        )
        result = await classifier.ainvoke([SystemMessage(content=prompt)])
        return IntentResult.model_validate(result)

    async def generate(self, message: str, history: list[dict], intent: IntentResult) -> str:
        context = [SystemMessage(content=SYSTEM_PROMPT)]
        context.extend(HumanMessage(content=item["content"]) for item in history[-20:] if item["role"] == "user")
        context.append(HumanMessage(content=message))
        if intent.requires_clarification and intent.clarification_question:
            return intent.clarification_question
        response = await self.model.ainvoke(context)
        return str(response.content)

    async def run(self, message: str, history: list[dict]) -> tuple[IntentResult, str]:
        async def classify_node(state: AssistantState) -> AssistantState:
            return {"intent": await self.classify(state["user_message"], state["history"])}

        async def response_node(state: AssistantState) -> AssistantState:
            return {"response": await self.generate(state["user_message"], state["history"], state["intent"])}

        graph = StateGraph(AssistantState)
        graph.add_node("classify", classify_node)
        graph.add_node("respond", response_node)
        graph.set_entry_point("classify")
        graph.add_edge("classify", "respond")
        graph.add_edge("respond", END)
        result = await graph.compile().ainvoke({"user_message": message, "history": history})
        return result["intent"], result["response"]

