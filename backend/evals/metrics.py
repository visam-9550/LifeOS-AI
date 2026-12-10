"""Evaluation metrics for intent classification (pure functions, unit-tested)."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field


@dataclass
class EvalCase:
    id: str
    message: str
    expected_primary: str
    expected_intents: list[str]
    expected_clarification: bool = False
    history: list[dict] = field(default_factory=list)
    expected_action: bool | None = None  # None: not scored (e.g. when clarification is expected)
    tags: list[str] = field(default_factory=list)


@dataclass
class Prediction:
    primary: str
    intents: list[str]
    clarification: bool
    latency_ms: float
    action: bool | None = None
    confidence: float | None = None


def _prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def _percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))] if ordered else 0.0


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def case_correct(case: EvalCase, pred: Prediction) -> bool:
    """A case passes only if the primary intent, the full intent set and the clarification decision are all right
    (and the action flag, when the case labels one). When a question is expected and asked, the guessed agent doesn't matter:
    a clarifying question never routes to an agent."""
    if case.expected_clarification and pred.clarification:
        return True
    return (case.expected_primary == pred.primary and set(case.expected_intents) == set(pred.intents)
            and case.expected_clarification == pred.clarification
            and (case.expected_action is None or pred.action is None or case.expected_action == pred.action))


def compute_metrics(cases: list[EvalCase], preds: list[Prediction]) -> dict:
    """Primary-intent accuracy + macro P/R/F1 (over classes present in gold or predictions),
    multi-intent exact match (set equality of all intents), clarification accuracy, action accuracy,
    confusion matrix, per-slice pass rate, confidence of right vs wrong answers, latency."""
    assert len(cases) == len(preds) and cases, "need at least one case"
    n = len(cases)
    pairs = list(zip(cases, preds))
    classes = sorted({c.expected_primary for c in cases} | {p.primary for p in preds})
    counts = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    confusion: dict[str, Counter] = {c: Counter() for c in classes}
    for case, pred in pairs:
        confusion[case.expected_primary][pred.primary] += 1
        if case.expected_primary == pred.primary:
            counts[pred.primary]["tp"] += 1
        else:
            counts[pred.primary]["fp"] += 1
            counts[case.expected_primary]["fn"] += 1
    per_class = {c: dict(zip(("precision", "recall", "f1"), _prf(**counts[c])), support=sum(1 for x in cases if x.expected_primary == c))
                 for c in classes}
    macro = {k: sum(v[k] for v in per_class.values()) / len(per_class) for k in ("precision", "recall", "f1")}

    # clarification: asked when it shouldn't (over) vs didn't ask when it should (under)
    over = sum(1 for c, p in pairs if p.clarification and not c.expected_clarification)
    under = sum(1 for c, p in pairs if c.expected_clarification and not p.clarification)

    acted = [(c, p) for c, p in pairs if c.expected_action is not None and p.action is not None]

    slices: dict[str, list[bool]] = defaultdict(list)
    for c, p in pairs:
        for tag in c.tags or ["untagged"]:
            slices[tag].append(case_correct(c, p))

    right = [p.confidence for c, p in pairs if p.confidence is not None and c.expected_primary == p.primary]
    wrong = [p.confidence for c, p in pairs if p.confidence is not None and c.expected_primary != p.primary]

    latencies = [p.latency_ms for p in preds]
    return {
        "n_cases": n,
        "intent_accuracy": sum(c.expected_primary == p.primary for c, p in pairs) / n,
        "macro_precision": macro["precision"], "macro_recall": macro["recall"], "macro_f1": macro["f1"],
        "multi_intent_exact_match": sum(set(c.expected_intents) == set(p.intents) for c, p in pairs) / n,
        "clarification_accuracy": sum(c.expected_clarification == p.clarification for c, p in pairs) / n,
        "over_clarifications": over, "under_clarifications": under,
        "action_accuracy": (sum(c.expected_action == p.action for c, p in acted) / len(acted)) if acted else None,
        "n_action_scored": len(acted),
        "case_pass_rate": sum(case_correct(c, p) for c, p in pairs) / n,
        "mean_confidence_correct": _mean(right), "mean_confidence_wrong": _mean(wrong),
        "latency_ms_mean": sum(latencies) / n, "latency_ms_p50": _percentile(latencies, 0.5),
        "latency_ms_p95": _percentile(latencies, 0.95),
        "per_class": per_class,
        "per_slice": {t: {"pass_rate": sum(v) / len(v), "n": len(v)} for t, v in sorted(slices.items())},
        "confusion": {gold: dict(row) for gold, row in confusion.items()},
    }


def stability(runs: list[list[Prediction]]) -> float:
    """Share of cases where every run gave the same primary intent, intent set, clarification and action."""
    if not runs or len(runs) < 2:
        return 1.0
    same = 0
    for preds in zip(*runs):
        keys = {(p.primary, frozenset(p.intents), p.clarification, p.action) for p in preds}
        same += len(keys) == 1
    return same / len(runs[0])
