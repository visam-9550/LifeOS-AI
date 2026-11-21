"""Module 3 Phase 9: behaviour under concurrency, volume and a failing model."""
import asyncio
import time

import pytest

from app.core.errors import LLMProviderError

F = "/api/v1/finance"
TX = f"{F}/transactions"


async def test_concurrent_identical_budgets_create_exactly_one(authed):
    body = {"category": "groceries", "amount": "5000", "currency": "INR", "period": "monthly"}
    results = await asyncio.gather(*[authed.post(f"{F}/budgets", json=body) for _ in range(6)])
    codes = sorted(r.status_code for r in results)
    assert codes.count(201) == 1, codes
    assert (await authed.get(f"{F}/budgets")).json()["items"].__len__() == 1


async def test_concurrent_identical_transactions_do_not_double_record(authed):
    body = {"amount": "450.00", "currency": "INR", "category": "groceries", "description": "Same shop", "date": "2026-11-02"}
    results = await asyncio.gather(*[authed.post(f"{TX}?kind=expense", json=body) for _ in range(6)])
    created = [r for r in results if r.status_code == 201]
    assert len(created) == 1, [r.status_code for r in results]
    assert (await authed.get(TX)).json()["total"] == 1


async def test_a_large_history_is_summarised_quickly_and_correctly(authed, db):
    from bson import ObjectId
    first = await authed.post(f"{TX}?kind=expense", json={"amount": "10.00", "currency": "INR", "category": "cat0", "description": "row 0"})
    assert first.status_code == 201, first.text
    template = await db.financial_transactions.find_one({})
    for n in range(1, 3000):
        await db.financial_transactions.insert_one({**{k: v for k, v in template.items() if k != "_id"}, "description": f"row {n}", "category": f"cat{n % 7}", "_id": ObjectId()})
    start = time.monotonic()
    summary = (await authed.get(f"{F}/analytics/summary?period=month")).json()
    trends = await authed.get(f"{F}/analytics/trends?months=6")
    elapsed = time.monotonic() - start
    assert trends.status_code == 200
    cur = summary["currencies"][0]
    assert cur["expense"] == "30000.00" and cur["transactions"] == 3000
    assert elapsed < 10, f"analytics on 3000 rows took {elapsed:.1f}s"


async def test_a_failing_model_never_blocks_recording_a_transaction(authed, llm):
    llm.fail_structured = LLMProviderError()
    llm.fail_complete = LLMProviderError()
    r = await authed.post(f"{TX}?kind=expense", json={"amount": "99.00", "currency": "INR", "description": "Mystery shop"})
    # Without a category or a confident guess the API asks; it must answer cleanly, never 500.
    assert r.status_code in (201, 422), r.text
