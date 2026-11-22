import pytest
from pydantic import ValidationError

from app.agents.supervisor.intent_classifier import LOW_CONFIDENCE_THRESHOLD, validate_intent_result
from app.agents.supervisor.intent_router import build_handoffs, decide_route
from app.schemas.intent import AgentName, Intent, IntentResult
from tests.fakes.fake_llm import make_intent


def test_confidence_is_clamped_into_zero_to_one_and_percentages_are_understood():
    def conf(v):
        return IntentResult(primary_intent="GENERAL", intents=["GENERAL"], intent_reason="x", confidence=v).confidence
    assert (conf(1.2), conf(-0.3), conf(85), conf(0.4)) == (1.0, 0.0, 0.85, 0.4)
    with pytest.raises(ValidationError):
        conf("high")


def test_unknown_intent_or_agent_names_are_rejected():
    base = dict(intent_reason="x", confidence=0.5, requires_action=False, requires_clarification=False, execution_summary="s")
    with pytest.raises(ValidationError):
        IntentResult(primary_intent="WEATHER", intents=["WEATHER"], target_agents=["general_assistant"], **base)
    # Agent names from the model are ignored (never trusted): they are derived from the validated intents.
    r = IntentResult(primary_intent="GENERAL", intents=["GENERAL"], target_agents=["evil_agent"], **base)
    assert [a.value for a in r.target_agents] == ["general_assistant"]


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


def test_handoff_availability_is_live_when_a_resolver_is_given():
    intent = make_intent([Intent.FINANCE, Intent.EMAIL], "r")
    handoffs = build_handoffs(intent, lambda i: i is Intent.FINANCE)
    assert {h["agent"]: h["available"] for h in handoffs} == {"finance_agent": True, "email_agent": False}


def test_response_prompt_reports_connectivity_and_has_no_stale_claim():
    from app.agents.supervisor.response_generator import ResponseGenerator
    gen = ResponseGenerator(None)  # type: ignore[arg-type]
    msgs = gen.build_messages(message="hi", history=[], summary=None, user_context={}, handoff=True,
                              intent=make_intent([Intent.FINANCE, Intent.EMAIL], "r"),
                              connected={"FINANCE": True, "EMAIL": False})
    text = msgs[0].content
    assert "connected and able to act: FINANCE" in text and "not connected: EMAIL" in text
    assert "are not connected yet" not in text


def test_cosmetic_model_mistakes_do_not_fail_classification():
    from app.schemas.intent import IntentResult
    r = IntentResult.model_validate({
        "primary_intent": "FINANCE", "intents": ["FINANCE", "GENERAL"], "target_agents": ["nonsense"], "intent_reason": "r" * 900,
        "confidence": 85, "execution_summary": "s" * 900, "clarification_question": "q" * 900,
        "extracted_entities": [{"name": "n" * 90, "value": 250}] + [{"name": "x", "value": "y"}] * 30})
    assert [a.value for a in r.target_agents] == ["finance_agent", "general_assistant"]
    assert len(r.intent_reason) == 600 and len(r.execution_summary) == 500 and len(r.clarification_question) == 500
    assert r.confidence == 0.85 and len(r.extracted_entities) == 20
    assert (r.extracted_entities[0].name, r.extracted_entities[0].value) == ("n" * 60, "250")


def test_genuinely_invalid_output_still_fails():
    import pytest
    from pydantic import ValidationError
    from app.schemas.intent import IntentResult
    with pytest.raises(ValidationError):
        IntentResult.model_validate({"primary_intent": "NOT_AN_INTENT", "intents": ["NOT_AN_INTENT"], "intent_reason": "x", "confidence": 0.5})
    with pytest.raises(ValidationError):
        IntentResult.model_validate({"primary_intent": "FINANCE", "intents": [], "intent_reason": "x", "confidence": 0.5})


def test_entities_sent_as_an_empty_or_plain_dict_are_accepted():
    """Seen from the real model: `extracted_entities: {}` when there are none (caused every plain question to fail)."""
    from app.schemas.intent import IntentResult
    base = {"primary_intent": "GENERAL", "intents": ["GENERAL"], "intent_reason": "x", "confidence": 0.9}
    assert IntentResult.model_validate({**base, "extracted_entities": {}}).extracted_entities == []
    assert IntentResult.model_validate({**base, "extracted_entities": None}).extracted_entities == []
    r = IntentResult.model_validate({**base, "extracted_entities": {"amount": 250, "empty": ""}})
    assert [(e.name, e.value) for e in r.extracted_entities] == [("amount", "250")]
