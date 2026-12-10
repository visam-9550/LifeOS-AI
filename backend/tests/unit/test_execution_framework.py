"""Unit tests for the execution framework: registries, state machine, plan validation, permissions and the tool executor."""
import pytest
from bson import ObjectId

from app.agents.registry import AGENT_REGISTRY, AgentRegistry
from app.core.errors import (AgentDisabledError, AgentNotFoundError, AuthorizationFailedError, InvalidExecutionPlanError,
                             MissingRequiredEntityError, ProviderNotConnectedError, ToolNotFoundError,
                             ToolValidationError, UnsupportedActionError)
from app.repositories.confirmation_repository import ConfirmationRepository
from app.repositories.tool_log_repository import ToolLogRepository
from app.repositories.user_repository import UserRepository
from app.schemas.execution import (ALLOWED_TRANSITIONS, TERMINAL_STATES, DraftField, DraftStep, ExecutionPlan, ExecutionState,
                                   ExecutionStep, PermissionCategory, PlanDraft, can_transition)
from app.schemas.intent import Intent
from app.services.permission_service import PermissionService
from app.services.planning_service import PlanningService
from app.tools.executor import ToolExecutor
from app.tools.providers import NoProvidersConnected
from app.tools.registry import ToolContext, ToolDefaults, ToolRegistry, ToolSpec
from app.utils.time import utcnow
from tests.conftest import make_settings
from tests.fakes.fake_llm import ScriptedLLM
from tests.fakes.fake_tools import Empty, Ok, install_test_tools, step

P, F, E = Intent.PLANNER, Intent.FINANCE, Intent.EMAIL
USER = ObjectId()


class Env:
    def __init__(self, db, **settings_overrides):
        self.settings = make_settings(**settings_overrides)
        self.tools = ToolRegistry()
        self.store = install_test_tools(self.tools)
        self.agents = AgentRegistry(self.settings, self.tools)
        self.planning = PlanningService(self.settings, ScriptedLLM(), self.tools, self.agents)
        self.logs = ToolLogRepository(db)
        self.executor = ToolExecutor(self.tools, self.logs, NoProvidersConnected(), ToolDefaults.from_settings(self.settings))
        self.permissions = PermissionService(tools=self.tools, agents=self.agents, users=UserRepository(db),
                                             confirmations=ConfirmationRepository(db), providers=NoProvidersConnected())

    def plan(self, *steps, allowed=(P, F, E), explicit=True):
        return self.planning.validate_draft(PlanDraft(steps=list(steps)), primary_intent=Intent(steps[0].agent),
                                            explicit_request=explicit, request_id="req1", allowed=list(allowed),
                                            unavailable=[])

    def ctx(self, step_id="step_1", execution_id=None):
        eid = execution_id or ObjectId()
        return ToolContext(user_id=USER, execution_id=eid, conversation_id=ObjectId(), step_id=step_id,
                           idempotency_key=f"{eid}:{step_id}", now=utcnow())


@pytest.fixture
def env(db):
    return Env(db)


def exec_step(env, action="CREATE_TASK", agent=P, **fields):
    return env.plan(step("s1", agent.value, action, **fields)).steps[0]


# ---------------------------------------------------------------- registries
def test_tool_registry_rejects_duplicates_and_general_agent(env):
    spec = env.tools.get("create_task")
    with pytest.raises(ValueError):
        env.tools.register(spec)
    clone = ToolSpec("other_name", "CREATE_TASK", P, "dup action", spec.input_model, spec.output_model, spec.handler,
                     PermissionCategory.INTERNAL_WRITE)
    with pytest.raises(ValueError):
        env.tools.register(clone)
    with pytest.raises(ValueError):
        env.tools.register(ToolSpec("g", "X", Intent.GENERAL, "", Empty, Ok, spec.handler, PermissionCategory.READ))


def test_unknown_action_and_tool_raise_typed_errors(env):
    with pytest.raises(UnsupportedActionError):
        env.tools.get_action(P, "NOPE")
    with pytest.raises(ToolNotFoundError):
        env.tools.get("nope")
    assert env.tools.get_action(P, " create_task ").name == "create_task"  # case/space-insensitive


def test_catalog_lists_only_requested_agents_without_internals(env):
    catalog = env.tools.catalog({P})
    assert {c["agent"] for c in catalog} == {"PLANNER"} and all(set(c) == {"agent", "action", "description", "fields"} for c in catalog)
    create = next(c for c in catalog if c["action"] == "CREATE_TASK")
    assert {"name": "title", "type": "string", "required": True, "description": ""} in create["fields"]


def test_agent_executability_is_live_and_respects_settings(db):
    env = Env(db)
    assert env.agents.is_executable(P) and env.agents.is_executable(E)
    assert not env.agents.is_executable(Intent.GENERAL) and not env.agents.is_executable(Intent.MEMORY)  # no tools registered
    off = Env(db, disabled_agents="planner")
    assert not off.agents.is_executable(P)
    with pytest.raises(AgentDisabledError):
        off.agents.require(P)
    with pytest.raises(AgentNotFoundError):
        env.agents.require(Intent.MEMORY)
    with pytest.raises(AgentNotFoundError):
        env.agents.require(Intent.GENERAL)
    assert not Env(db, execution_enabled=False).agents.is_executable(P)  # global kill switch


def test_module1_agent_registry_is_unchanged():
    assert AGENT_REGISTRY[Intent.GENERAL].available and not AGENT_REGISTRY[Intent.PLANNER].available
    assert AGENT_REGISTRY[Intent.PLANNER].display_name == "Planner Agent"


def test_unknown_agent_name_in_settings_is_rejected():
    with pytest.raises(ValueError):
        make_settings(disabled_agents="PLANNER,TELEPORT")


# ---------------------------------------------------------------- state machine and plan hash
def test_state_machine_only_allows_forward_transitions():
    assert can_transition(ExecutionState.PLANNING, ExecutionState.AWAITING_CONFIRMATION)
    assert can_transition(ExecutionState.AUTHORIZED, ExecutionState.RUNNING)
    assert not can_transition(ExecutionState.AWAITING_CONFIRMATION, ExecutionState.RUNNING)  # must pass AUTHORIZED
    assert not can_transition(ExecutionState.COMPLETED, ExecutionState.RUNNING)
    assert all(ALLOWED_TRANSITIONS[s] == frozenset() for s in TERMINAL_STATES)
    assert set(ALLOWED_TRANSITIONS) == set(ExecutionState)


def test_plan_hash_binds_user_and_every_parameter(env):
    base = env.plan(step("s1", "PLANNER", "DELETE_TASK", task_id="a"))
    assert base.compute_hash("u1") == base.compute_hash("u1")
    assert base.compute_hash("u1") != base.compute_hash("u2")
    other = env.plan(step("s1", "PLANNER", "DELETE_TASK", task_id="b"))
    assert base.compute_hash("u1") != other.compute_hash("u1")
    unconfirmed = base.model_copy(update={"explicit_request": False})
    assert base.compute_hash("u1") != unconfirmed.compute_hash("u1")


# ---------------------------------------------------------------- planning validation
def test_valid_draft_becomes_canonical_plan_with_server_side_risk(env):
    plan = env.plan(step("x", "PLANNER", "create_task", title="Write", due_date="2026-11-21"),
                    step("y", "PLANNER", "DELETE_TASK", ["x"], task_id="t1"))
    assert [s.step_id for s in plan.steps] == ["step_1", "step_2"] and plan.steps[1].depends_on == ["step_1"]
    assert plan.steps[0].action == "CREATE_TASK" and plan.steps[0].category is PermissionCategory.INTERNAL_WRITE
    assert plan.steps[0].input["due_date"].startswith("2026-11-21")  # normalized to canonical JSON
    assert plan.steps[1].requires_confirmation and plan.requires_confirmation and plan.status == "REQUIRES_CONFIRMATION"


def test_dependencies_are_topologically_ordered(env):
    plan = env.plan(step("b", "PLANNER", "CREATE_TASK", ["a"], title="second"), step("a", "PLANNER", "CREATE_TASK", title="first"))
    assert [s.input["title"] for s in plan.steps] == ["first", "second"] and plan.steps[1].depends_on == ["step_1"]


@pytest.mark.parametrize("steps", [
    [step("a", "PLANNER", "CREATE_TASK", ["b"], title="x"), step("b", "PLANNER", "CREATE_TASK", ["a"], title="y")],  # cycle
    [step("a", "PLANNER", "CREATE_TASK", ["a"], title="x")],  # self dependency
    [step("a", "PLANNER", "CREATE_TASK", ["ghost"], title="x")],  # unknown dependency
    [step("a", "PLANNER", "CREATE_TASK", title="x"), step("a", "PLANNER", "CREATE_TASK", title="y")],  # duplicate ref
])
def test_invalid_dependency_graphs_are_rejected(env, steps):
    with pytest.raises(InvalidExecutionPlanError):
        env.plan(*steps)


def test_too_many_steps_and_empty_plans_are_rejected(db):
    small = Env(db, execution_max_steps=2)
    with pytest.raises(InvalidExecutionPlanError):
        small.plan(*[step(f"s{i}", "PLANNER", "LIST_TASKS") for i in range(3)])
    with pytest.raises(UnsupportedActionError):
        small.planning.validate_draft(PlanDraft(steps=[]), primary_intent=P, explicit_request=True, request_id="r",
                                      allowed=[P], unavailable=[])


def test_missing_and_invalid_inputs_have_distinct_typed_errors(env):
    with pytest.raises(MissingRequiredEntityError) as missing:
        env.plan(step("s1", "FINANCE", "CREATE_BUDGET", category="food"))
    assert missing.value.details == [{"field": "amount", "message": "required", "action": "CREATE_BUDGET"}]
    with pytest.raises(ToolValidationError) as bad:
        env.plan(step("s1", "FINANCE", "CREATE_BUDGET", category="food", amount="-5"))
    assert bad.value.details[0]["field"] == "amount" and "-5" not in str(bad.value.details)  # values are not echoed
    with pytest.raises(ToolValidationError):
        env.plan(step("s1", "PLANNER", "CREATE_REMINDER", task="x", frequency="hourly"))


def test_agent_not_requested_or_unknown_action_is_never_rerouted(env):
    with pytest.raises(UnsupportedActionError):
        env.plan(step("s1", "EMAIL", "SEND_EMAIL", to="a@b.c", body="x"), allowed=(P,))
    with pytest.raises(UnsupportedActionError):
        env.plan(step("s1", "PLANNER", "SEND_EMAIL", to="a@b.c", body="x"))  # right words, wrong agent
    with pytest.raises(AgentNotFoundError):
        env.plan(step("s1", "MEMORY", "SAVE_MEMORY"), allowed=(Intent.MEMORY,))
    with pytest.raises(AgentNotFoundError):
        env.plan(step("s1", "GENERAL", "ANYTHING"), allowed=(Intent.GENERAL,))


def test_duplicate_field_names_are_rejected(env):
    draft = DraftStep(ref="a", agent=P, action="CREATE_TASK",
                      fields=[DraftField(name="title", value="one"), DraftField(name="title", value="two")])
    with pytest.raises(InvalidExecutionPlanError):
        env.planning.validate_draft(PlanDraft(steps=[draft]), primary_intent=P, explicit_request=True, request_id="r",
                                    allowed=[P], unavailable=[])


def test_revalidate_detects_a_plan_that_no_longer_matches_the_registry(env):
    plan = env.plan(step("s1", "PLANNER", "DELETE_TASK", task_id="t"))
    env.planning.revalidate(plan)
    forged = plan.model_copy(deep=True)
    forged.steps[0].requires_confirmation = False  # attacker downgrades the risk flag
    with pytest.raises(InvalidExecutionPlanError):
        env.planning.revalidate(forged)
    forged = plan.model_copy(deep=True)
    forged.steps[0].tool_name = "list_tasks"
    with pytest.raises(ToolNotFoundError):
        env.planning.revalidate(forged)
    forged = plan.model_copy(deep=True)
    forged.steps[0].input = {}
    with pytest.raises(MissingRequiredEntityError):
        env.planning.revalidate(forged)


def test_revalidate_rejects_disabled_agent(db):
    env = Env(db)
    plan = env.plan(step("s1", "PLANNER", "LIST_TASKS"))
    env.agents._settings = make_settings(disabled_agents="PLANNER")
    with pytest.raises(AgentDisabledError):
        env.planning.revalidate(plan)


# ---------------------------------------------------------------- permissions
async def test_permission_decisions_by_category(env):
    read = env.plan(step("s1", "PLANNER", "LIST_TASKS"), explicit=False)
    assert (await env.permissions.authorize_plan(USER, read)).requires_confirmation is False
    write = env.plan(step("s1", "PLANNER", "CREATE_TASK", title="x"), explicit=True)
    assert (await env.permissions.authorize_plan(USER, write)).requires_confirmation is False
    implicit = env.plan(step("s1", "PLANNER", "CREATE_TASK", title="x"), explicit=False)  # not explicitly asked: one-click confirmation first
    assert implicit.requires_confirmation and (await env.permissions.authorize_plan(USER, implicit)).requires_confirmation is True
    with pytest.raises(AuthorizationFailedError):  # a plan that skips that confirmation is still refused
        await env.permissions.authorize_plan(USER, implicit.model_copy(update={"requires_confirmation": False}))
    consequential = env.plan(step("s1", "PLANNER", "DELETE_TASK", task_id="t"))
    assert (await env.permissions.authorize_plan(USER, consequential)).requires_confirmation is True


async def test_unconnected_provider_is_denied_before_confirmation(env):
    plan = env.plan(step("s1", "EMAIL", "SEND_EMAIL", to="a@b.c", body="hi"))
    with pytest.raises(ProviderNotConnectedError):
        await env.permissions.authorize_plan(USER, plan)


# ---------------------------------------------------------------- executor
async def test_executor_runs_validated_step_and_logs_digest_not_input(env, db):
    s = exec_step(env, title="Secret title")
    outcome = await env.executor.run(env.ctx(), s)
    assert outcome.ok and outcome.output["title"] == "Secret title" and outcome.summary == "Created task 'Secret title'."
    log = db.tool_execution_logs.docs[0] if hasattr(db.tool_execution_logs, "docs") else None
    if log is not None:
        assert log["status"] == "succeeded" and "Secret title" not in str({k: v for k, v in log.items() if k != "output"})


async def test_executor_revalidates_input_even_if_plan_was_forged(env):
    forged = exec_step(env, title="ok").model_copy(update={"input": {"title": ""}})
    outcome = await env.executor.run(env.ctx(), forged)
    assert not outcome.ok and outcome.error_code == "tool_validation_failed"
    assert env.store.calls["create_task"] == 0


async def test_executor_rejects_tool_name_mismatch(env):
    forged = exec_step(env, title="ok").model_copy(update={"tool_name": "delete_task"})
    with pytest.raises(ToolNotFoundError):
        await env.executor.run(env.ctx(), forged)


async def test_same_step_never_runs_twice(env):
    s, ctx = exec_step(env, title="once"), env.ctx()
    first = await env.executor.run(ctx, s)
    second = await env.executor.run(ctx, s)
    assert first.ok and second.ok and second.reused and second.output == first.output
    assert env.store.calls["create_task"] == 1


async def test_unfinished_claim_is_not_rerun(env):
    s, ctx = exec_step(env, title="crashed mid-way"), env.ctx()
    await env.logs.claim(ctx.user_id, ctx.execution_id, ctx.step_id, "create_task", "digest")  # claimed but never completed
    outcome = await env.executor.run(ctx, s)
    assert not outcome.ok and outcome.error_code == "execution_outcome_unknown" and env.store.calls["create_task"] == 0


async def test_retries_only_for_idempotent_tools_and_stop_at_policy(env):
    env.store.flaky_failures = 5
    outcome = await env.executor.run(env.ctx(), exec_step(env, "FLAKY_READ", F))
    assert not outcome.ok and outcome.error_code == "provider_error" and outcome.attempts == 3  # 1 + 2 retries
    outcome = await env.executor.run(env.ctx(), exec_step(env, "FAIL_WRITE", F))
    assert not outcome.ok and outcome.attempts == 1 and env.store.calls["fail_write"] == 1


async def test_timeout_and_unexpected_errors_are_typed_and_redacted(env):
    assert (await env.executor.run(env.ctx(), exec_step(env, "SLOW_READ", F))).error_code == "tool_timeout"
    crashed = await env.executor.run(env.ctx(), exec_step(env, "CRASH_WRITE"))
    assert crashed.error_code == "execution_failed" and "sk-" not in (crashed.error_message or "") and "boom" not in (crashed.error_message or "")


async def test_provider_requirement_is_checked_at_run_time_too(env):
    outcome = await env.executor.run(env.ctx(), exec_step(env, "SEND_EMAIL", E, to="a@b.c", body="hi"))
    assert outcome.error_code == "provider_not_connected" and env.store.calls["send_email"] == 0


async def test_invalid_handler_output_is_rejected(env):
    outcome = await env.executor.run(env.ctx(), exec_step(env, "BAD_OUTPUT"))
    assert not outcome.ok and outcome.error_code == "execution_failed"


def test_execution_step_model_is_strict_about_categories():
    with pytest.raises(ValueError):
        ExecutionStep(step_id="s", agent=P, action="A", tool_name="t", input={}, category="Z")  # type: ignore[arg-type]
    assert ExecutionPlan.model_fields["status"].annotation is not None


async def test_faulty_describe_and_render_hooks_never_break_planning_or_a_successful_step(db):
    from dataclasses import replace
    env = Env(db)
    spec = env.tools.get("create_task")
    broken = replace(spec, name="broken_task", action="BROKEN_TASK",
                     describe=lambda i: 1 / 0, render=lambda o: 1 / 0)
    env.tools.register(broken)
    plan = env.plan(step("s1", "PLANNER", "BROKEN_TASK", title="still works"))
    assert plan.steps[0].description == "Create a task"  # fell back to the tool's plain description
    outcome = await env.executor.run(env.ctx(), plan.steps[0])
    assert outcome.ok and outcome.summary == "Done." and env.store.calls["create_task"] == 1


def test_screen_hook_refuses_input_during_planning_and_revalidation(db):
    from dataclasses import replace
    from app.core.errors import SensitiveDataError
    env = Env(db)
    spec = env.tools.get("create_task")

    def refuse(i):
        if "secret" in i.title:
            raise SensitiveDataError()
    env.tools.register(replace(spec, name="screened_task", action="SCREENED_TASK", screen=refuse))
    assert env.plan(step("s1", "PLANNER", "SCREENED_TASK", title="fine")).steps[0].input["title"] == "fine"
    with pytest.raises(SensitiveDataError):  # refused before any plan exists, so nothing can be persisted
        env.plan(step("s1", "PLANNER", "SCREENED_TASK", title="my secret"))
    good = env.plan(step("s1", "PLANNER", "SCREENED_TASK", title="fine"))
    forged = good.model_copy(deep=True)
    forged.steps[0].input = {"title": "my secret", "due_date": None}
    with pytest.raises(SensitiveDataError):  # a stored plan is screened again before confirmation/execution
        env.planning.revalidate(forged)
