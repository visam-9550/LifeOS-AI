import pytest
from pydantic import ValidationError

from app.agents.supervisor.intent_classifier import LOW_CONFIDENCE_THRESHOLD, validate_intent_result
from app.agents.supervisor.intent_router import build_handoffs, decide_route
from app.schemas.intent import AgentName, Intent, IntentResult
from tests.fakes.fake_llm import make_intent


def test_confidence_must_be_between_zero_and_one():
    with pytest.raises(ValidationError):
        IntentResult(primary_intent="GENERAL", intents=["GENERAL"], target_agents=["general_assistant"], intent_reason="x",
                     confidence=1.2, requires_action=False, requires_clarification=False, execution_summary="s")


def test_unknown_intent_or_agent_names_are_rejected():
    base = dict(intent_reason="x", confidence=0.5, requires_action=False, requires_clarification=False, execution_summary="s")
    with pytest.raises(ValidationError):
        IntentResult(primary_intent="WEATHER", intents=["WEATHER"], target_agents=["general_assistant"], **base)
    with pytest.raises(ValidationError):
        IntentResult(primary_intent="GENERAL", intents=["GENERAL"], target_agents=["evil_agent"], **base)


def test_primary_is_first_and_intents_are_deduplicated():
    r = IntentResult(primary_intent="LEARNING", intents=["PLANNER", "LEARNING", "PLANNER"],
                     target_agents=["learning_agent"], intent_reason="x", confidence=0.8, requires_action=True,
                     requires_clarification=False, execution_summary="s")
    assert r.intents == [Intent.LEARNING, Intent.PLANNER]


def test_validation_derives_agents_from_intents_so_llm_cannot_invent_routing():
    raw = make_intent([Intent.LEARNING, Intent.PLANNER], "r")
    raw.target_agents = [AgentName.FINANCE]  # model "hallucinated" the wrong agent
    fixed = validate_intent_result(raw)
    assert fixed.target_agents == [AgentName.LEARNING, AgentName.PLANNER]


def test_low_confidence_specialist_guess_triggers_clarification():
    fixed = validate_intent_result(make_intent([Intent.FINANCE], "r", confidence=LOW_CONFIDENCE_THRESHOLD - 0.1))
    assert fixed.requires_clarification is True
    # general low-confidence answers are not blocked by clarification
    assert validate_intent_result(make_intent([Intent.GENERAL], "r", confidence=0.1)).requires_clarification is False


def test_clarification_question_dropped_when_no_clarification_needed():
    raw = make_intent([Intent.GENERAL], "r")
    raw.clarification_question = "stray?"
    assert validate_intent_result(raw).clarification_question is None


def test_routing_general_vs_handoff():
    assert decide_route(make_intent([Intent.GENERAL], "r")).route == "general"
    decision = decide_route(make_intent([Intent.LEARNING, Intent.PLANNER], "r"))
    assert (decision.route, decision.execution_status) == ("handoff", "handoff_prepared")


def test_handoff_metadata_marks_specialists_unavailable_and_skips_general():
    handoffs = build_handoffs(make_intent([Intent.FINANCE, Intent.GENERAL], "r", entities=[("amount", "250")]))
    assert [h["agent"] for h in handoffs] == ["finance_agent"]
    assert handoffs[0]["available"] is False and handoffs[0]["entities"] == [{"name": "amount", "value": "250"}]
