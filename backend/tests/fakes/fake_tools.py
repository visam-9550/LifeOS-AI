"""TEST-ONLY tools used to exercise the execution framework. They are never registered by application code.

They are real handlers with real side effects on an in-memory store (so tests can assert "exactly once"),
not stand-ins for production tools: Phase 2 registers the real Planner/Finance/Learning/Memory tools.
"""
import asyncio
from collections import Counter
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.core.errors import ProviderError
from app.schemas.execution import DraftField, DraftStep, PermissionCategory
from app.schemas.intent import Intent
from app.tools.registry import ToolRegistry, ToolSpec


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due_date: datetime | None = None


class TaskOut(BaseModel):
    task_id: str
    title: str


class ListIn(BaseModel):
    status: str | None = None


class ListOut(BaseModel):
    count: int


class DeleteIn(BaseModel):
    task_id: str = Field(min_length=1)


class DeleteOut(BaseModel):
    deleted: bool


class BudgetIn(BaseModel):
    category: str = Field(min_length=1)
    amount: Decimal = Field(gt=0)
    currency: str = "INR"


class BudgetOut(BaseModel):
    budget_id: str
    amount: Decimal


class ReminderIn(BaseModel):
    task: str = Field(min_length=1)
    frequency: Literal["daily", "weekly"]
    day: str | None = None


class ReminderOut(BaseModel):
    reminder_id: str


class Empty(BaseModel):
    pass


class Ok(BaseModel):
    ok: bool = True


class Strict(BaseModel):
    value: int  # required: a handler returning anything else must be rejected by output validation


class SendIn(BaseModel):
    to: str
    body: str


class Store:
    def __init__(self) -> None:
        self.tasks: dict[str, dict] = {}  # keyed by idempotency key => dedupe
        self.deleted: list[str] = []
        self.budgets: list[dict] = []
        self.reminders: list[dict] = []
        self.calls: Counter[str] = Counter()
        self.flaky_failures = 0  # how many calls to flaky_read should fail before succeeding
        self.order: list[str] = []  # tool names in execution order


def install_test_tools(registry: ToolRegistry) -> Store:
    store = Store()

    async def create_task(ctx, inp: TaskIn):
        store.calls["create_task"] += 1
        store.order.append("create_task")
        if ctx.idempotency_key not in store.tasks:
            store.tasks[ctx.idempotency_key] = {"title": inp.title, "user_id": ctx.user_id}
        return TaskOut(task_id=ctx.idempotency_key, title=inp.title)

    async def list_tasks(ctx, inp: ListIn):
        store.calls["list_tasks"] += 1
        return ListOut(count=sum(1 for t in store.tasks.values() if t["user_id"] == ctx.user_id))

    async def delete_task(ctx, inp: DeleteIn):
        store.calls["delete_task"] += 1
        store.deleted.append(inp.task_id)
        return DeleteOut(deleted=True)

    async def create_budget(ctx, inp: BudgetIn):
        store.calls["create_budget"] += 1
        store.order.append("create_budget")
        store.budgets.append({"category": inp.category, "amount": inp.amount, "currency": inp.currency})
        return BudgetOut(budget_id=f"b{len(store.budgets)}", amount=inp.amount)

    async def create_reminder(ctx, inp: ReminderIn):
        store.calls["create_reminder"] += 1
        store.order.append("create_reminder")
        store.reminders.append(inp.model_dump())
        return ReminderOut(reminder_id=f"r{len(store.reminders)}")

    async def flaky_read(ctx, inp: Empty):
        store.calls["flaky_read"] += 1
        if store.flaky_failures > 0:
            store.flaky_failures -= 1
            raise ProviderError()
        return Ok()

    async def slow_read(ctx, inp: Empty):
        store.calls["slow_read"] += 1
        await asyncio.sleep(1)
        return Ok()

    async def fail_write(ctx, inp: Empty):
        store.calls["fail_write"] += 1
        raise ProviderError()

    async def crash_write(ctx, inp: Empty):
        store.calls["crash_write"] += 1
        raise RuntimeError("boom api key sk-abcdefgh12345678 leaked")

    async def bad_output(ctx, inp: Empty):
        store.calls["bad_output"] += 1
        return {"unexpected": True}  # not an Ok model: output validation must reject it

    async def send_email(ctx, inp: SendIn):
        store.calls["send_email"] += 1
        return Ok()

    A, B, C = PermissionCategory.READ, PermissionCategory.INTERNAL_WRITE, PermissionCategory.CONSEQUENTIAL
    P, F, E = Intent.PLANNER, Intent.FINANCE, Intent.EMAIL
    specs = [
        ToolSpec("create_task", "CREATE_TASK", P, "Create a task", TaskIn, TaskOut, create_task, B, idempotency="key",
                 render=lambda o: f"Created task '{o.title}'.", describe=lambda i: f"Create task '{i.title}'"),
        ToolSpec("list_tasks", "LIST_TASKS", P, "List tasks", ListIn, ListOut, list_tasks, A, idempotency="read_only",
                 render=lambda o: f"You have {o.count} task(s)."),
        ToolSpec("delete_task", "DELETE_TASK", P, "Delete a task", DeleteIn, DeleteOut, delete_task, C, idempotency="key",
                 render=lambda o: "Task deleted.", describe=lambda i: f"Delete task {i.task_id}"),
        ToolSpec("create_reminder", "CREATE_REMINDER", P, "Create a reminder", ReminderIn, ReminderOut, create_reminder, B,
                 idempotency="key", render=lambda o: "Reminder created.",
                 describe=lambda i: f"Remind you: {i.task} ({i.frequency})"),
        ToolSpec("crash_write", "CRASH_WRITE", P, "Crashing tool", Empty, Ok, crash_write, B),
        ToolSpec("bad_output", "BAD_OUTPUT", P, "Returns an invalid output", Empty, Strict, bad_output, B),
        ToolSpec("create_budget", "CREATE_BUDGET", F, "Create a budget", BudgetIn, BudgetOut, create_budget, B,
                 idempotency="key", render=lambda o: f"Budget of {o.amount} created.",
                 describe=lambda i: f"Create {i.category} budget of {i.amount} {i.currency}"),
        ToolSpec("flaky_read", "FLAKY_READ", F, "Flaky read", Empty, Ok, flaky_read, A, idempotency="read_only",
                 max_retries=2),
        ToolSpec("slow_read", "SLOW_READ", F, "Slow read", Empty, Ok, slow_read, A, idempotency="read_only",
                 timeout_seconds=0.05, max_retries=0),
        ToolSpec("fail_write", "FAIL_WRITE", F, "Always fails", Empty, Ok, fail_write, B),
        ToolSpec("send_email", "SEND_EMAIL", E, "Send an email", SendIn, Ok, send_email, C, requires_provider="gmail",
                 describe=lambda i: f"Send email to {i.to}"),
    ]
    for spec in specs:
        registry.register(spec)
    return store


def step(ref: str, agent: str, action: str, depends_on: list[str] | None = None, **fields: str) -> DraftStep:
    return DraftStep(ref=ref, agent=Intent(agent), action=action, depends_on=depends_on or [],
                     fields=[DraftField(name=k, value=v) for k, v in fields.items()])
