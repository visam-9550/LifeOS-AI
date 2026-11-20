"""Evaluation metrics for intent classification (pure functions, unit-tested)."""
from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class EvalCase:
    id: str
    message: str
    expected_primary: str
    expected_intents: list[str]
    expected_clarification: bool = False
    history: list[dict] = field(default_factory=list)


@dataclass
class Prediction:
    primary: str
    intents: list[str]
    clarification: bool
    latency_ms: float


def _prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def _percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))] if ordered else 0.0


def compute_metrics(cases: list[EvalCase], preds: list[Prediction]) -> dict:
    """Primary-intent accuracy + macro P/R/F1 (over classes present in gold or predictions),
    multi-intent exact match (set equality of all intents), clarification accuracy, latency."""
    assert len(cases) == len(preds) and cases, "need at least one case"
    n = len(cases)
    classes = sorted({c.expected_primary for c in cases} | {p.primary for p in preds})
    counts = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    for case, pred in zip(cases, preds):
        if case.expected_primary == pred.primary:
            counts[pred.primary]["tp"] += 1
        else:
            counts[pred.primary]["fp"] += 1
            counts[case.expected_primary]["fn"] += 1
    per_class = {c: dict(zip(("precision", "recall", "f1"), _prf(**counts[c])), support=sum(1 for x in cases if x.expected_primary == c))
                 for c in classes}
    macro = {k: sum(v[k] for v in per_class.values()) / len(per_class) for k in ("precision", "recall", "f1")}
    latencies = [p.latency_ms for p in preds]
    return {
        "n_cases": n,
        "intent_accuracy": sum(c.expected_primary == p.primary for c, p in zip(cases, preds)) / n,
        "macro_precision": macro["precision"], "macro_recall": macro["recall"], "macro_f1": macro["f1"],
        "multi_intent_exact_match": sum(set(c.expected_intents) == set(p.intents) for c, p in zip(cases, preds)) / n,
        "clarification_accuracy": sum(c.expected_clarification == p.clarification for c, p in zip(cases, preds)) / n,
        "latency_ms_mean": sum(latencies) / n, "latency_ms_p50": _percentile(latencies, 0.5),
        "latency_ms_p95": _percentile(latencies, 0.95),
        "per_class": per_class,
    }
