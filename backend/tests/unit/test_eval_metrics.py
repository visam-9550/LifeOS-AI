import json
from pathlib import Path

import pytest

from app.schemas.intent import Intent
from evals.metrics import EvalCase, Prediction, compute_metrics


def case(primary, intents=None, clar=False):
    return EvalCase(id="x", message="m", expected_primary=primary, expected_intents=intents or [primary], expected_clarification=clar)


def pred(primary, intents=None, clar=False, ms=100.0):
    return Prediction(primary, intents or [primary], clar, ms)


def test_perfect_predictions_score_one():
    cases = [case("GENERAL"), case("FINANCE"), case("LEARNING", ["LEARNING", "PLANNER"])]
    preds = [pred("GENERAL"), pred("FINANCE"), pred("LEARNING", ["PLANNER", "LEARNING"])]  # set equality ignores order
    m = compute_metrics(cases, preds)
    assert m["intent_accuracy"] == m["macro_f1"] == m["multi_intent_exact_match"] == m["clarification_accuracy"] == 1.0


def test_hand_computed_macro_metrics():
    # gold: A A B B ; pred: A B B B  -> A: tp1 fp0 fn1 (P=1,R=.5,F1=2/3); B: tp2 fp1 fn0 (P=2/3,R=1,F1=.8)
    cases = [case("A"), case("A"), case("B"), case("B")]
    preds = [pred("A"), pred("B"), pred("B"), pred("B")]
    m = compute_metrics(cases, preds)
    assert m["intent_accuracy"] == pytest.approx(0.75)
    assert m["macro_precision"] == pytest.approx((1 + 2 / 3) / 2)
    assert m["macro_recall"] == pytest.approx((0.5 + 1) / 2)
    assert m["macro_f1"] == pytest.approx((2 / 3 + 0.8) / 2)


def test_multi_intent_clarification_and_latency():
    cases = [case("LEARNING", ["LEARNING", "PLANNER"]), case("PLANNER", clar=True)]
    preds = [pred("LEARNING", ["LEARNING"], ms=100), pred("PLANNER", clar=False, ms=300)]
    m = compute_metrics(cases, preds)
    assert m["multi_intent_exact_match"] == 0.5 and m["clarification_accuracy"] == 0.5
    assert m["latency_ms_mean"] == 200 and m["latency_ms_p95"] == 300


def test_dataset_is_well_formed_and_uses_valid_intents():
    data = json.loads((Path(__file__).parents[2] / "evals" / "intent_dataset.json").read_text(encoding="utf-8"))
    valid = {i.value for i in Intent}
    assert len(data) >= 50
    ids = [c["id"] for c in data]
    assert len(ids) == len(set(ids))
    for c in data:
        assert c["expected_primary"] in valid and set(c["expected_intents"]) <= valid
        assert c["expected_primary"] in c["expected_intents"]
    assert {c["expected_primary"] for c in data} == valid  # every intent represented
    assert any(len(c["expected_intents"]) > 1 for c in data) and any(c["expected_clarification"] for c in data)


def test_action_slices_confusion_and_over_under_clarification():
    from evals.metrics import EvalCase as C, Prediction as P
    cases = [C("a", "m", "FINANCE", ["FINANCE"], expected_action=True, tags=["finance_statement"]),
             C("b", "m", "CALENDAR", ["CALENDAR"], expected_action=False, tags=["no_over_clarify"]),
             C("c", "m", "EMAIL", ["EMAIL"], expected_clarification=True, tags=["clarification"])]
    preds = [P("FINANCE", ["FINANCE"], False, 1, action=False, confidence=0.9),   # wrong action flag
             P("PLANNER", ["PLANNER"], True, 1, action=False, confidence=0.4),    # wrong intent + needless question
             P("EMAIL", ["EMAIL"], False, 1, action=True, confidence=0.8)]        # did not ask (action not scored)
    m = compute_metrics(cases, preds)
    assert m["action_accuracy"] == 0.5 and m["n_action_scored"] == 2
    assert m["over_clarifications"] == 1 and m["under_clarifications"] == 1
    assert m["case_pass_rate"] == 0.0
    assert m["confusion"]["CALENDAR"] == {"PLANNER": 1}
    assert m["per_slice"]["finance_statement"] == {"pass_rate": 0.0, "n": 1}
    assert m["mean_confidence_correct"] == pytest.approx(0.85) and m["mean_confidence_wrong"] == pytest.approx(0.4)


def test_stability_counts_cases_where_all_runs_agree():
    from evals.metrics import stability
    r1 = [pred("A"), pred("B")]
    r2 = [pred("A"), pred("C")]
    assert stability([r1, r2]) == 0.5 and stability([r1]) == 1.0
