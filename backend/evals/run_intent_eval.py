"""Run the curated intent dataset through the REAL configured LLM provider and report metrics.

    cd backend && python -m evals.run_intent_eval [--runs 3] [--limit N] [--out evals/results.json]

Requires the provider API key in backend/.env. Nothing here is mocked: numbers printed are what the
configured model actually produced on this dataset (a small curated set: treat as a regression
signal, not a general benchmark). Without a key the script exits with a clear message.

Each case is sent `--runs` times. Metrics are reported per run and averaged; `stability` is the share of
cases where every run agreed, and the error list shows cases that failed in at least one run.
"""
import argparse
import asyncio
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from app.agents.supervisor.intent_classifier import IntentClassifier
from app.core.config import get_settings
from app.services.llm_service import build_llm_service
from evals.metrics import EvalCase, Prediction, case_correct, compute_metrics, stability

DATASET = Path(__file__).with_name("intent_dataset.json")
AVERAGED = ("intent_accuracy", "macro_precision", "macro_recall", "macro_f1", "multi_intent_exact_match", "clarification_accuracy",
            "action_accuracy", "case_pass_rate", "over_clarifications", "under_clarifications", "latency_ms_mean", "latency_ms_p50",
            "latency_ms_p95", "mean_confidence_correct", "mean_confidence_wrong")


def load_cases() -> list[EvalCase]:
    return [EvalCase(**c) for c in json.loads(DATASET.read_text(encoding="utf-8"))]


async def one_run(classifier: IntentClassifier, cases: list[EvalCase], concurrency: int) -> tuple[list[Prediction | None], list[dict]]:
    sem = asyncio.Semaphore(concurrency)
    failures: list[dict] = []

    async def one(case: EvalCase) -> Prediction | None:
        async with sem:
            start = time.perf_counter()
            try:
                r = await classifier.classify(case.message, case.history, None, {})
            except Exception as exc:  # a failed call is reported, never silently scored
                cause = exc.__cause__
                failures.append({"id": case.id, "message": case.message, "error": type(exc).__name__,
                                 "cause": f"{type(cause).__name__}: {str(cause)[:300]}" if cause else None})
                return None
            return Prediction(r.primary_intent.value, [i.value for i in r.intents], r.requires_clarification,
                              (time.perf_counter() - start) * 1000, r.requires_action, r.confidence)

    return list(await asyncio.gather(*(one(c) for c in cases))), failures


async def run(limit: int | None, runs: int, concurrency: int = 6) -> dict:
    settings = get_settings()
    if not settings.llm_configured:
        sys.exit(f"LLM provider '{settings.llm_provider}' is not configured: set its API key in backend/.env to run the evaluation.")
    classifier = IntentClassifier(build_llm_service(settings))
    cases = load_cases()[:limit]

    all_preds: list[list[Prediction | None]] = []
    failures: list[dict] = []
    for i in range(runs):
        preds, fails = await one_run(classifier, cases, concurrency)
        all_preds.append(preds)
        failures += [{**f, "run": i + 1} for f in fails]
        print(f"run {i + 1}/{runs} done ({len(fails)} failed call(s))", file=sys.stderr)

    # score only cases that succeeded in every run, so all runs are compared on the same set
    ok = [k for k in range(len(cases)) if all(p[k] is not None for p in all_preds)]
    scored = [cases[k] for k in ok]
    run_preds = [[p[k] for k in ok] for p in all_preds]
    per_run = [compute_metrics(scored, preds) for preds in run_preds]

    report = dict(per_run[0])  # per_class / per_slice / confusion come from run 1; headline numbers are averaged below
    for key in AVERAGED:
        vals = [m[key] for m in per_run if m[key] is not None]
        report[key] = sum(vals) / len(vals) if vals else None
        report[f"{key}_by_run"] = [m[key] for m in per_run]
    report["per_slice"] = {t: {"pass_rate": sum(m["per_slice"][t]["pass_rate"] for m in per_run) / runs, "n": v["n"]}
                           for t, v in per_run[0]["per_slice"].items()}
    report["stability"] = stability(run_preds)
    report.update(runs=runs, n_attempted=len(cases), failed_calls=failures, provider=settings.llm_provider,
                  model=settings.openai_model if settings.llm_provider == "openai" else settings.gemini_model,
                  generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))

    errors = []
    for idx, case in enumerate(scored):
        outs = [preds[idx] for preds in run_preds]
        fails = [p for p in outs if not case_correct(case, p)]
        if fails:
            errors.append({"id": case.id, "message": case.message, "tags": case.tags, "history": bool(case.history),
                           "expected": {"primary": case.expected_primary, "intents": case.expected_intents,
                                        "clarification": case.expected_clarification, "action": case.expected_action},
                           "failed_runs": len(fails),
                           "got": [{"primary": p.primary, "intents": p.intents, "clarification": p.clarification,
                                    "action": p.action, "confidence": p.confidence} for p in outs]})
    report["errors"] = errors
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--out", default=str(Path(__file__).with_name("results.json")))
    args = parser.parse_args()
    result = asyncio.run(run(args.limit, args.runs))
    Path(args.out).write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in result.items()
                      if k in AVERAGED or k in ("n_cases", "stability", "runs", "model")}, indent=2))
    print(f"{len(result['errors'])} case(s) failed in at least one run; details in {args.out}")
