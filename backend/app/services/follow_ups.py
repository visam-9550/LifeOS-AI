"""Follow-ups for assistant replies: the questions that must be answered before a request can be completed, and a few next steps.

Two sources, never mixed:
- Execution replies (an action was planned): built DETERMINISTICALLY from the persisted execution record (its error code, the missing or invalid
  fields, the action that ran). No model call, so nothing here can invent a success or a requirement.
- Conversational replies: one short structured model call reads the user's message and the reply and proposes (a) questions the user must answer
  for the reply to be complete, only when it really cannot be complete without them, and (b) up to three next prompts. It is optional and fail-safe:
  any problem (timeout, provider error, odd output) simply means no follow-ups.
"""
import asyncio
import logging
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.schemas.assistant import FollowUp, FollowUpLink, FollowUpQuestion
from app.schemas.intent import Intent

log = logging.getLogger("lifeos.follow_ups")

# Natural questions for the fields tools ask for. Anything not listed falls back to "What should the <field> be?".
FIELD_QUESTIONS: dict[str, str] = {
    "amount": "How much was it?",
    "currency": "Which currency is it in?",
    "description": "What was it for?",
    "category": "Which category should it go under?",
    "date": "Which date? (for example today, or 2026-12-05)",
    "due_date": "When is it due?",
    "remind_at": "When should I remind you? (date and time)",
    "start": "When does it start? (date and time, e.g. tomorrow at 3 pm)",
    "end": "When does it end?",
    "duration_minutes": "How long should it be?",
    "title": "What should it be called?",
    "new_title": "What should the new title be?",
    "event": "Which event do you mean? (its title or the day it's on)",
    "task": "Which task do you mean?",
    "reminder": "Which reminder do you mean?",
    "message": "What should the reminder say?",
    "frequency": "How often? (once, daily, weekly or monthly)",
    "topic": "Which topic or skill is this about?",
    "goal": "What is the goal?",
    "level": "What is your current level? (beginner, intermediate or advanced)",
    "query": "What should I search for?",
    "item": "Which item do you mean?",
    "thread": "Which email conversation do you mean?",
    "message_id": "Which email do you mean?",
    "draft": "Which draft do you mean?",
    "to": "Who should it go to? (email address)",
    "subject": "What should the subject be?",
    "instruction": "What should the reply say?",
    "period": "For which period? (this week, this month, last month…)",
    "limit_amount": "What is the budget limit?",
    "target_amount": "How much do you want to save?",
    "attendees": "Who should be invited? (email addresses)",
    "location": "Where is it?",
    "content": "What should I remember?",
}

FIELD_OPTIONS: dict[str, list[str]] = {
    "frequency": ["Once", "Daily", "Weekly", "Monthly"],
    "level": ["Beginner", "Intermediate", "Advanced"],
    "period": ["This week", "This month", "Last month"],
    "duration_minutes": ["30 minutes", "1 hour", "2 hours"],
    "start": ["Today", "Tomorrow morning", "Tomorrow afternoon"],
    "currency": ["INR", "USD", "EUR"],
}

# One-click next steps after an action succeeded (phrased as the user would type them).
NEXT_STEPS: dict[str, list[str]] = {
    "CREATE_EVENT": ["Show my schedule for that day", "Am I free tomorrow afternoon?"],
    "UPDATE_EVENT": ["Show my schedule for that day"],
    "CANCEL_EVENT": ["What's on my calendar this week?"],
    "LIST_EVENTS": ["Am I free tomorrow afternoon?", "Add an event"],
    "GET_EVENT": ["Move it by one hour", "Add a reminder 30 minutes before"],
    "CHECK_AVAILABILITY": ["Book the first free slot", "What's on my calendar this week?"],
    "CREATE_EXPENSE": ["How much have I spent this month?", "How are my budgets doing?"],
    "CREATE_INCOME": ["Show my finance summary for this month"],
    "LIST_TRANSACTIONS": ["How much have I spent this month?"],
    "GET_BUDGET_STATUS": ["Which category did I spend most on?"],
    "GENERATE_EXPENSE_REPORT": ["Compare with last month", "How are my budgets doing?"],
    "CREATE_BUDGET": ["How are my budgets doing?"],
    "CREATE_TASK": ["Show my upcoming tasks", "Remind me about it the day before"],
    "LIST_TASKS": ["What's overdue?"],
    "GET_UPCOMING_TASKS": ["Make a plan for today"],
    "CREATE_REMINDER": ["Show my reminders"],
    "CREATE_PLAN": ["Show my upcoming tasks"],
    "SEARCH_EMAILS": ["Summarize the first one", "Find emails that need a reply"],
    "SUMMARIZE_EMAIL": ["Draft a reply", "Extract the action items"],
    "DRAFT_EMAIL": ["Make it shorter", "Make it more formal"],
    "REPLY_EMAIL": ["Make it shorter", "Make it more formal"],
    "FIND_IMPORTANT_EMAILS": ["Summarize the most important one"],
    "EXTRACT_EMAIL_ACTIONS": ["Add the first one to my calendar"],
    "GENERATE_ROADMAP": ["What should I study today?"],
    "GENERATE_LEARNING_ROADMAP": ["What should I study today?"],
    "CREATE_LEARNING_GOAL": ["Create a roadmap for it"],
    "GET_LEARNING_PROGRESS": ["What should I study next?"],
    "SAVE_MEMORY": ["What do you remember about me?"],
}

CONNECT_LINKS: dict[str, FollowUpLink] = {
    Intent.CALENDAR.value: FollowUpLink(label="Connect Google Calendar", href="/calendar"),
    Intent.EMAIL.value: FollowUpLink(label="Connect Gmail", href="/email"),
}


def _label(field: str) -> str:
    return field.rsplit(".", 1)[-1].replace("_", " ")


def question_for(field: str) -> FollowUpQuestion:
    key = field.rsplit(".", 1)[-1]
    return FollowUpQuestion(question=FIELD_QUESTIONS.get(key, f"What should the {_label(key)} be?"), field=key, required=True,
                            options=FIELD_OPTIONS.get(key, []))


def _action_words(action: str | None) -> str:
    return action.replace("_", " ").lower() if action else "do that"


def _numbered(lead: str, questions: list[FollowUpQuestion]) -> str:
    lines = [f"{i}. {q.question}" + (f" ({' / '.join(q.options)})" if q.options and len(q.options) <= 4 else "") for i, q in enumerate(questions, 1)]
    return lead + "\n" + "\n".join(lines)


def _options_from_text(message: str) -> list[str]:
    """Quoted choices in an "ambiguous" message ("Several events match: 'Team sync' (Mon …); 'Team sync' (Tue …). Which one?")."""
    choices = message.split(":", 1)[1] if ":" in message else message  # the list follows the first colon ("… matches 'x': 'A', 'B'.")
    found = re.findall(r"'([^']{1,80})'(?:\s*\(([^)]{1,80})\))?", choices)
    out = [f"{name} ({when})" if when else name for name, when in found]
    return list(dict.fromkeys(out))[:6]


def _which_one(options: list[str]) -> tuple[FollowUp, str]:
    lead = "I found more than one match. Which one do you mean?"
    q = FollowUpQuestion(question="Which one do you mean?", options=options)
    text = lead + ("\n" + "\n".join(f"{i}. {o}" for i, o in enumerate(options, 1)) if options else "")
    return FollowUp(lead=lead, questions=[q]), text


def from_execution(record: Any) -> tuple[FollowUp | None, str | None]:
    """(follow-up, replacement reply text or None). The replacement is used when the record is waiting for details, so the reply itself asks
    clear numbered questions instead of reporting a raw field name."""
    status = record.status
    error = record.error or {}
    code = error.get("code")
    steps = [record.steps[s] for s in record.step_order if s in record.steps] if getattr(record, "step_order", None) else list(record.steps.values())
    actions = [s.get("action") for s in ((record.plan or {}).get("steps") or []) if isinstance(s, dict)]

    if status == "FAILED":
        details = error.get("details") or []
        if code == "missing_required_entity":
            fields = [d.get("field") for d in details if isinstance(d, dict) and d.get("field")]
            action = next((d.get("action") for d in details if isinstance(d, dict) and d.get("action")), None)
            questions = [question_for(f) for f in dict.fromkeys(fields)][:6]
            if not questions:
                return FollowUp(lead=error.get("message"), questions=[FollowUpQuestion(question=error.get("message") or "What details should I use?")]), None
            lead = f"To {_action_words(action)}, I need {'one more detail' if len(questions) == 1 else f'{len(questions)} more details'}:"
            return FollowUp(lead=lead, questions=questions), _numbered(lead, questions)
        if code == "tool_validation_failed":
            if "category or a description" in (error.get("message") or ""):
                q = FollowUpQuestion(question="What was it for? (for example salary, lunch, rent)", field="description")
                lead = "I need one more detail:"
                return FollowUp(lead=lead, questions=[q]), _numbered(lead, [q])
            fields = [d for d in details if isinstance(d, dict) and d.get("field")]
            if fields:
                questions = [FollowUpQuestion(question=f"The {_label(d['field'])} isn't right ({d.get('message', 'invalid')}). What should it be?", field=d["field"].rsplit('.', 1)[-1],
                                              options=FIELD_OPTIONS.get(d["field"].rsplit('.', 1)[-1], [])) for d in fields][:6]
                lead = "Some details need fixing before I can do that:"
                return FollowUp(lead=lead, questions=questions), _numbered(lead, questions)
            return FollowUp(lead=error.get("message"), questions=[FollowUpQuestion(question=error.get("message") or "Which details should I use?")]), None
        if code == "ambiguous_reference":
            options = [d["option"] for d in details if isinstance(d, dict) and d.get("option")] or _options_from_text(error.get("message", ""))
            return _which_one(options)
        if code == "provider_not_connected":
            link = CONNECT_LINKS.get(record.intent)
            return (FollowUp(links=[link]) if link else None), None
        if code == "authorization_failed" and "explicitly ask" in (error.get("message") or ""):
            return FollowUp(suggestions=["Yes, go ahead"]), None
        # a step failed while running: its own message may be a question (e.g. "When should the event be? …")
        failed = [s for s in steps if getattr(s, "status", "") == "FAILED"]
        for s in failed:
            if s.error_code == "ambiguous_reference":
                return _which_one(_options_from_text(s.error_message or ""))
            if s.error_code == "ambiguous_category":
                msg = s.error_message or ""
                options = [o.strip(" .") for o in msg.split("Options include:", 1)[1].split(",")][:8] if "Options include:" in msg else []
                lead = msg.split(" Options include:", 1)[0] or "Which category fits?"
                q = FollowUpQuestion(question="Which category fits?", field="category", options=[o for o in options if o])
                return FollowUp(lead=lead, questions=[q]), lead
            if s.error_code in ("tool_validation_failed", "missing_required_entity") and s.error_message:
                return FollowUp(questions=[FollowUpQuestion(question=s.error_message)]), None
            if s.error_code == "provider_not_connected" and CONNECT_LINKS.get(record.intent):
                return FollowUp(links=[CONNECT_LINKS[record.intent]]), None
        return None, None

    if status in ("COMPLETED", "PARTIALLY_COMPLETED"):
        nexts: list[str] = []
        for a in actions:
            nexts += NEXT_STEPS.get((a or "").upper(), [])
        nexts = list(dict.fromkeys(nexts))[:3]
        return (FollowUp(suggestions=nexts) if nexts else None), None
    if status == "EXPIRED":
        return FollowUp(suggestions=["Ask again"]), None
    return None, None


# ---------------------------------------------------------------- conversational replies (model-proposed, validated)
class _QuestionDraft(BaseModel):  # lenient on purpose: an extra item or a long string is trimmed later, never a reason to lose everything
    question: str
    options: list[str] = Field(default_factory=list)


class FollowUpDraft(BaseModel):
    must_ask: list[_QuestionDraft] = Field(default_factory=list, description="Questions the user MUST answer before the request can be completed. Empty when the reply is complete.")
    next_prompts: list[str] = Field(default_factory=list, description="Up to 3 short messages the user might send next, in the user's own voice.")


FOLLOW_UP_SYSTEM = """You review an AI assistant's reply and propose what comes next. Return JSON only.

must_ask: questions the user MUST answer before their request can be fully handled (missing dates, amounts, names, choices). Leave it EMPTY when the
reply already answers the request. Each question is short, specific and asks for one thing. Add 2-4 options ONLY when the answer is one of a few
obvious choices (a category, a frequency, yes/no, a part of the day); never for amounts, names, titles or free text, and never as ranges. Never ask for
passwords, card numbers or other secrets.

next_prompts: up to 3 short follow-up messages (max 10 words each) the USER might send next, written in the user's voice ("Make it a weekly plan",
"Show me an example"). They must be directly useful continuations of this exchange, never generic ("Tell me more"). No numbering, no quotes."""


def _clean(text: str, limit: int) -> str:
    return " ".join(text.split()).strip(" \"'`-•“”‘’")[:limit]


def validate_draft(draft: Any, *, clarification: bool) -> FollowUp | None:
    if not isinstance(draft, FollowUpDraft):
        return None
    questions = []
    for q in draft.must_ask[:4]:
        text = _clean(q.question, 300)
        if len(text) >= 5 and text not in [x.question for x in questions]:
            questions.append(FollowUpQuestion(question=text, options=[o for o in (_clean(o, 60) for o in q.options[:4]) if o]))
    suggestions = [s for s in (_clean(p, 80) for p in draft.next_prompts[:3]) if len(s) >= 3]
    out = FollowUp(lead=("I need a few details first:" if clarification and len(questions) > 1 else None), questions=questions,
                   suggestions=list(dict.fromkeys(suggestions)))
    return None if out.empty() else out


async def propose(llm: Any, *, user_message: str, reply: str, clarification: bool, timeout: float) -> FollowUp | None:
    """Model-proposed follow-ups for a conversational reply. Never raises."""
    task = ("The assistant could not continue without more information, so must_ask must list exactly what is needed."
            if clarification else "Only list must_ask questions if the reply genuinely cannot be complete without them.")
    messages = [SystemMessage(content=FOLLOW_UP_SYSTEM),
                HumanMessage(content=f"{task}\n\nUSER MESSAGE:\n{user_message[:3000]}\n\nASSISTANT REPLY:\n{reply[:4000]}")]
    try:
        draft = await asyncio.wait_for(llm.structured(FollowUpDraft, messages), timeout)
    except Exception as exc:  # noqa: BLE001  suggestions are a nicety: no suggestions, never an error
        log.info("follow-up suggestions skipped: %s", type(exc).__name__)
        return None
    return validate_draft(draft, clarification=clarification)
