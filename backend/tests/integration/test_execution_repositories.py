"""Execution persistence: ownership scoping, idempotent creation, compare-and-set transitions, unique claims.
Runs on the in-memory fake, or on real MongoDB when TEST_MONGODB_URL is set (which also verifies the real indexes)."""
import asyncio
import os
from datetime import timedelta

import pytest
from bson import ObjectId

from app.repositories.confirmation_repository import ConfirmationRepository
from app.repositories.execution_repository import ExecutionRepository
from app.repositories.tool_log_repository import ToolLogRepository
from app.schemas.execution import (ExecutionPlan, ExecutionState, ExecutionStep, PermissionCategory)
from app.schemas.intent import Intent
from app.utils.time import utcnow

REAL_DB = bool(os.environ.get("TEST_MONGODB_URL"))


def make_plan(request_id="m1") -> ExecutionPlan:
    step = ExecutionStep(step_id="step_1", agent=Intent.PLANNER, action="CREATE_TASK", tool_name="create_task",
                         input={"title": "x"}, category=PermissionCategory.INTERNAL_WRITE, description="Create task 'x'")
    return ExecutionPlan(request_id=request_id, primary_intent=Intent.PLANNER, steps=[step], explicit_request=True,
                         requires_confirmation=False, status="READY")


async def new_execution(repo, user=None, message=None, state=ExecutionState.PLANNING):
    user, message = user or ObjectId(), message or ObjectId()
    plan = make_plan(str(message))
    record, created = await repo.create(user_id=user, conversation_id=ObjectId(), user_message_id=message, intent="PLANNER",
                                        plan=plan, plan_hash=plan.compute_hash(str(user)), state=state)
    return record, created, user, message


async def test_create_is_idempotent_per_user_message(db):
    repo = ExecutionRepository(db)
    first, created, user, message = await new_execution(repo)
    again, created_again = (await repo.create(user_id=user, conversation_id=first.conversation_id, user_message_id=message,
                                              intent="PLANNER", plan=make_plan(), plan_hash="h", state=ExecutionState.PLANNING))
    assert created and not created_again and again.id == first.id
    assert first.status == "PLANNING" and first.step_order == ["step_1"] and first.steps["step_1"].status == "PENDING"


async def test_reads_are_scoped_to_the_owner(db):
    repo = ExecutionRepository(db)
    record, _, alice, _ = await new_execution(repo)
    await new_execution(repo)  # someone else's
    assert await repo.get(alice, record.id) and await repo.get(ObjectId(), record.id) is None
    items, total = await repo.list_page(alice, page=1, page_size=10)
    assert total == 1 and items[0].id == record.id
    assert await repo.get_by_message(ObjectId(), record.user_message_id) is None


async def test_transition_is_compare_and_set_and_rejects_illegal_moves(db):
    repo = ExecutionRepository(db)
    record, _, user, _ = await new_execution(repo)
    assert await repo.transition(user, record.id, [ExecutionState.PLANNING], ExecutionState.AUTHORIZED)
    assert not await repo.transition(user, record.id, [ExecutionState.PLANNING], ExecutionState.AUTHORIZED)  # already moved
    assert not await repo.transition(ObjectId(), record.id, [ExecutionState.AUTHORIZED], ExecutionState.RUNNING)  # not the owner
    with pytest.raises(ValueError):
        await repo.transition(user, record.id, [ExecutionState.COMPLETED], ExecutionState.RUNNING)  # illegal in the state machine
    assert (await repo.get(user, record.id)).status == "AUTHORIZED"


async def test_only_one_concurrent_caller_wins_a_transition(db):
    repo = ExecutionRepository(db)
    record, _, user, _ = await new_execution(repo, state=ExecutionState.AUTHORIZED)
    results = await asyncio.gather(*[repo.transition(user, record.id, [ExecutionState.AUTHORIZED], ExecutionState.RUNNING)
                                     for _ in range(5)])
    assert results.count(True) == 1


async def test_step_updates_are_guarded_by_execution_state(db):
    repo = ExecutionRepository(db)
    record, _, user, _ = await new_execution(repo)
    assert not await repo.update_step(user, record.id, "step_1", {"status": "RUNNING"}, only_in=[ExecutionState.RUNNING])
    await repo.transition(user, record.id, [ExecutionState.PLANNING], ExecutionState.AUTHORIZED)
    await repo.transition(user, record.id, [ExecutionState.AUTHORIZED], ExecutionState.RUNNING)
    assert await repo.update_step(user, record.id, "step_1", {"status": "SUCCEEDED", "summary": "ok"}, only_in=[ExecutionState.RUNNING])
    step = (await repo.get(user, record.id)).steps["step_1"]
    assert step.status == "SUCCEEDED" and step.summary == "ok"


async def test_confirmation_is_single_use_hash_bound_and_expires(db):
    confirmations = ConfirmationRepository(db)
    user, execution = ObjectId(), ObjectId()
    now = utcnow()
    await confirmations.create(user, execution, "a" * 64, now + timedelta(minutes=5))
    assert not await confirmations.confirm(user, execution, "b" * 64, now)  # wrong plan hash
    assert not await confirmations.confirm(ObjectId(), execution, "a" * 64, now)  # wrong user
    assert not await confirmations.confirm(user, execution, "a" * 64, now + timedelta(minutes=6))  # expired
    results = await asyncio.gather(*[confirmations.confirm(user, execution, "a" * 64, now) for _ in range(4)])
    assert results.count(True) == 1  # exactly one winner
    assert (await confirmations.get(user, execution)).status == "confirmed"
    assert not await confirmations.close(user, execution, "cancelled")  # a confirmed approval cannot be cancelled here


async def test_confirmation_create_is_idempotent(db):
    confirmations = ConfirmationRepository(db)
    user, execution = ObjectId(), ObjectId()
    one = await confirmations.create(user, execution, "a" * 64, utcnow() + timedelta(minutes=5))
    two = await confirmations.create(user, execution, "c" * 64, utcnow() + timedelta(minutes=9))
    assert one.id == two.id and two.plan_hash == "a" * 64  # the original approval request is never replaced


async def test_tool_claim_is_unique_per_step(db):
    logs = ToolLogRepository(db)
    user, execution = ObjectId(), ObjectId()
    claimed, log = await logs.claim(user, execution, "step_1", "create_task", "d1")
    again, existing = await logs.claim(user, execution, "step_1", "create_task", "d1")
    other, _ = await logs.claim(user, execution, "step_2", "create_task", "d2")
    assert claimed and not again and other and existing.id == log.id
    await logs.complete(log.id, user, status="succeeded", attempts=1, latency_ms=3, output={"x": 1})
    _, done = await logs.claim(user, execution, "step_1", "create_task", "d1")
    assert done.status == "succeeded" and done.output == {"x": 1}


@pytest.mark.skipif(not REAL_DB, reason="index inspection requires a real MongoDB (set TEST_MONGODB_URL)")
async def test_real_execution_indexes_exist(db):
    names = {coll: set(await getattr(db, coll).index_information())
             for coll in ("execution_plans", "executions", "tool_execution_logs", "pending_confirmations")}
    assert "uniq_plan_per_message" in names["execution_plans"]
    assert {"uniq_execution_per_message", "user_created"} <= names["executions"]
    assert {"uniq_step_claim", "ttl_tool_logs"} <= names["tool_execution_logs"]
    assert {"uniq_confirmation_per_execution", "ttl_confirmations"} <= names["pending_confirmations"]


@pytest.mark.skipif(not REAL_DB, reason="index inspection requires a real MongoDB (set TEST_MONGODB_URL)")
async def test_real_domain_indexes_exist_and_enforce_uniqueness(db):
    names = {coll: set(await getattr(db, coll).index_information()) for coll in
             ("tasks", "reminders", "financial_transactions", "budgets", "learning_goals", "learning_progress", "memories")}
    assert "user_status_due" in names["tasks"] and {"user_status_next", "due_scan"} <= names["reminders"]
    assert {"user_deleted_date", "user_category_date"} <= names["financial_transactions"] and "uniq_budget" in names["budgets"]
    assert "user_goal_created" in names["learning_progress"] and {"user_deleted_category", "ttl_purge"} <= names["memories"]
    from decimal import Decimal
    from app.repositories.finance_repository import BudgetRepository
    repo, user = BudgetRepository(db), ObjectId()
    fields = {"category": "food", "currency": "INR", "period": "monthly", "amount": Decimal("100.00")}
    assert await repo.create(user, fields) is not None and await repo.create(user, fields) is None  # unique budget per period
    stored = await db.budgets.find_one({"user_id": user})
    assert str(stored["amount"]) == "100.00"  # round-trips as Decimal128 on a real server
