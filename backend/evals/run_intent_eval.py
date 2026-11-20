"""Run the curated intent dataset through the REAL configured LLM provider and report metrics.

    cd backend && python -m evals.run_intent_eval [--limit N] [--out evals/results.json]

Requires the provider API key in backend/.env. Nothing here is mocked: numbers printed are what the
configured model actually produced on this dataset (a small curated set: treat as a regression
signal, not a general benchmark). Without a key the script exits with a clear message.
"""
import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

from app.agents.supervisor.intent_classifier import IntentClassifier
from app.core.config import get_settings
from app.services.llm_service import build_llm_service
from evals.metrics import EvalCase, Prediction, compute_metrics

DATASET = Path(__file__).with_name("intent_dataset.json")


def load_cases() -> list[EvalCase]:
    return [EvalCase(**c) for c in json.loads(DATASET.read_text(encoding="utf-8"))]


async def run(limit: int | None, concurrency: int = 4) -> dict:
    settings = get_settings()
    if not settings.llm_configured:
        sys.exit(f"LLM provider '{settings.llm_provider}' is not configured: set its API key in backend/.env to run the evaluation.")
    classifier = IntentClassifier(build_llm_service(settings))
    cases = load_cases()[:limit]
    sem = asyncio.Semaphore(concurrency)

    failures: list[dict] = []

    async def one(case: EvalCase) -> Prediction | None:
        async with sem:
            start = time.perf_counter()
            try:
                result = await classifier.classify(case.message, case.history, None, {})
            except Exception as exc:  # a failed call is reported, never silently scored
                cause = exc.__cause__
                failures.append({"id": case.id, "message": case.message, "error": type(exc).__name__,
                                 "cause": f"{type(cause).__name__}: {str(cause)[:300]}" if cause else None})
                return None
            return Prediction(result.primary_intent.value, [i.value for i in result.intents],
                              result.requires_clarification, (time.perf_counter() - start) * 1000)

    raw = await asyncio.gather(*(one(c) for c in cases))
    scored = [(c, p) for c, p in zip(cases, raw) if p is not None]
    cases, preds = [c for c, _ in scored], [p for _, p in scored]
    report = compute_metrics(cases, list(preds))
    report["failed_calls"] = failures
    report["n_attempted"] = len(raw)
    report["provider"], report["model"] = settings.llm_provider, getattr(settings, f"{'openai' if settings.llm_provider == 'openai' else 'gemini'}_model")
    report["errors"] = [{"id": c.id, "message": c.message, "expected": c.expected_intents, "got": p.intents}
                        for c, p in zip(cases, preds) if set(c.expected_intents) != set(p.intents)]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int)
    parser.add_argument("--out", default=str(Path(__file__).with_name("results.json")))
    args = parser.parse_args()
    result = asyncio.run(run(args.limit))
    Path(args.out).write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in result.items()
                      if k not in ("per_class", "errors")}, indent=2))
    print(f"{len(result['errors'])} case(s) differ from expected intents; details in {args.out}")
