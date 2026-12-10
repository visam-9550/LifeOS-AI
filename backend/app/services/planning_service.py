"""Execution planning: LLM draft -> deterministic validation -> canonical ExecutionPlan.

The LLM may only *propose* steps. Everything that matters (agent, action, tool, typed inputs, dependencies, risk,
confirmation) is decided or verified here against the registries. Nothing is executed from unvalidated model output.
"""
import json
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import ValidationError

from app.agents.registry import AgentRegistry
from app.agents.supervisor.intent_classifier import ContextMessage, format_history
from app.utils.when import date_table, default_currency, describe_from, local_now_text, stated_currencies
from app.core.config import Settings
from app.core.errors import (InvalidExecutionPlanError, MissingRequiredEntityError, ToolNotFoundError, ToolValidationError,
                             UnsupportedActionError)
from app.prompts.planning_prompt import PLANNING_SYSTEM_PROMPT, PLANNING_USER_TEMPLATE
from app.schemas.execution import DraftField, DraftStep, ExecutionPlan, ExecutionStep, PermissionCategory, PlanDraft
from app.schemas.intent import Intent, IntentResult
from app.services.llm_service import LLMProvider
from app.tools.registry import ToolRegistry, ToolSpec
from app.utils.time import utcnow


def _topological_order(refs: list[str], deps: dict[str, list[str]]) -> list[str]:
    """Stable Kahn ordering; raises on unknown dependency, self-dependency or cycle."""
    known = set(refs)
    for ref, parents in deps.items():
        for parent in parents:
            if parent not in known or parent == ref:
                raise InvalidExecutionPlanError()
    remaining, ordered = list(refs), []
    while remaining:
        ready = [r for r in remaining if all(p in ordered for p in deps[r])]
        if not ready:
            raise InvalidExecutionPlanError()  # cycle
        ordered.append(ready[0])
        remaining.remove(ready[0])
    return ordered


# Agents whose reversible changes may be offered for one-click confirmation when the user only mentioned them ("lunch was 250 today").
# Email is excluded (drafting or sending because someone mused about it would be intrusive), and so is anything consequential.
IMPLICIT_CONFIRM_AGENTS = {Intent.FINANCE, Intent.PLANNER, Intent.CALENDAR, Intent.MEMORY, Intent.LEARNING, Intent.SHOPPING}


def implicit_confirmable(steps: list[ExecutionStep]) -> bool:
    writes = [s for s in steps if s.category is not PermissionCategory.READ]
    return bool(writes) and all(s.category is PermissionCategory.INTERNAL_WRITE and s.agent in IMPLICIT_CONFIRM_AGENTS for s in writes)


class PlanningService:
    def __init__(self, settings: Settings, llm: LLMProvider, tools: ToolRegistry, agents: AgentRegistry) -> None:
        self._settings = settings
        self._llm = llm
        self._tools = tools
        self._agents = agents

    # ------------------------------------------------------------------ public
    async def build_plan(self, *, intent: IntentResult, message: str, history: list[ContextMessage], summary: str | None,
                         user_context: dict[str, Any], request_id: str) -> ExecutionPlan:
        specialists = [i for i in intent.intents if i is not Intent.GENERAL]
        executable = self._agents.executable_intents(specialists)
        if not executable:
            raise UnsupportedActionError()
        catalog = self._tools.catalog(set(executable))
        tz = user_context.get("timezone", "UTC")
        user_prompt = PLANNING_USER_TEMPLATE.format(
            now=user_context.get("now_utc") or utcnow().strftime("%Y-%m-%d %H:%M UTC"), local_now=local_now_text(tz), dates=date_table(tz),
            currency=default_currency(tz) or "none (ask)",
            timezone=tz, agents=", ".join(i.value for i in executable),
            catalog=json.dumps(catalog, indent=1), summary=summary or "(none)", history=format_history(history),
            message=message)
        messages = [SystemMessage(content=PLANNING_SYSTEM_PROMPT), HumanMessage(content=user_prompt)]
        draft = await self._llm.structured(PlanDraft, messages)
        empty = self._steps_missing_required(draft)
        if empty:  # the model sometimes returns an action with no fields at all: ask once more, naming what to fill
            retry = await self._llm.structured(PlanDraft, [*messages, HumanMessage(content=(
                "Your plan left required fields empty: " + "; ".join(empty) + ". Return the plan again with every field the user's message "
                "gives filled in (use the user's own words for names and titles). Leave a field out only if the message really doesn't say it."))])
            if retry.steps and len(self._steps_missing_required(retry)) < len(empty):
                draft = retry
        draft = self._fix_currency(draft, message, history, tz)
        draft = self._fill_description(draft, message)
        return self.validate_draft(draft, primary_intent=intent.primary_intent, explicit_request=intent.requires_action,
                                   request_id=request_id, allowed=executable,
                                   unavailable=[i for i in specialists if i not in executable])

    def _fix_currency(self, draft: PlanDraft, message: str, history: list[ContextMessage], tz: str) -> PlanDraft:
        """A currency must come from the user, never from the model's guess ("499 for Netflix" is not USD). A stated currency is kept; otherwise
        the user's default currency (from their timezone) is used, and when there is none the field is left out so the user is asked."""
        said = stated_currencies(" ".join([message, *[m["content"] for m in history[-4:] if m.get("role") == "user"]]))
        fallback = default_currency(tz)
        steps = []
        for step in draft.steps:
            try:
                spec = self._tools.get_action(step.agent, step.action)
            except Exception:  # noqa: BLE001  unknown actions are rejected by validation later
                steps.append(step)
                continue
            if "currency" not in spec.input_model.model_fields:
                steps.append(step)
                continue
            fields = [f for f in step.fields if f.name.strip() != "currency"]
            given = next((f.value.strip().upper() for f in step.fields if f.name.strip() == "currency"), None)
            # stated by the user > the user's default currency > (no default known) the planner's value, as before
            code = given if given and given in said else (next(iter(said)) if len(said) == 1 else fallback or given)
            if code:
                fields.append(DraftField(name="currency", value=code))
            steps.append(step.model_copy(update={"fields": fields}))
        return draft.model_copy(update={"steps": steps})

    def _steps_missing_required(self, draft: PlanDraft) -> list[str]:
        """'s1 UPDATE_EVENT: event' for each step whose tool has required fields the draft left out (unknown actions are left to validation)."""
        out = []
        for st in draft.steps:
            try:
                spec = self._tools.get_action(st.agent, st.action)
            except Exception:  # noqa: BLE001  unknown action: validation reports it
                continue
            given = {f.name.strip() for f in st.fields if f.value.strip()}
            required = [n for n, f in spec.input_model.model_fields.items() if f.is_required()]
            aliases = {n: set(getattr(f.validation_alias, "choices", None) or []) for n, f in spec.input_model.model_fields.items()}
            missing = [n for n in required if n not in given and not (aliases.get(n, set()) & given)]
            if missing:
                out.append(f"{st.ref} {st.action}: {', '.join(missing)}")
        return out

    @staticmethod
    def _fill_description(draft: PlanDraft, message: str) -> PlanDraft:
        """A transaction the model left without category AND description ("Record my salary income of 50000 INR") gets the user's own words for
        what it was for ("salary"), instead of failing on a detail the user did give. Only for a single-transaction request."""
        tx = [s for s in draft.steps if s.action.upper() in ("CREATE_EXPENSE", "CREATE_INCOME")]
        if len(tx) != 1:
            return draft
        names = {f.name.strip() for f in tx[0].fields if f.value.strip()}
        if names & {"category", "description"}:
            return draft
        words = describe_from(message)
        if not words:
            return draft
        fixed = tx[0].model_copy(update={"fields": [*tx[0].fields, DraftField(name="description", value=words)]})
        return draft.model_copy(update={"steps": [fixed if s is tx[0] else s for s in draft.steps]})

    def validate_draft(self, draft: PlanDraft, *, primary_intent: Intent, explicit_request: bool, request_id: str,
                       allowed: list[Intent], unavailable: list[Intent]) -> ExecutionPlan:
        if not draft.steps:
            raise UnsupportedActionError()
        if len(draft.steps) > self._settings.execution_max_steps:
            raise InvalidExecutionPlanError()
        refs = [s.ref for s in draft.steps]
        if len(set(refs)) != len(refs):
            raise InvalidExecutionPlanError()
        by_ref = {s.ref: s for s in draft.steps}
        order = _topological_order(refs, {s.ref: list(dict.fromkeys(s.depends_on)) for s in draft.steps})
        ids = {ref: f"step_{n}" for n, ref in enumerate(order, start=1)}
        steps = [self._build_step(by_ref[ref], ids, allowed) for ref in order]
        # A change the user did not explicitly ask for ("I spent 250 on lunch" read as a mere mention) is offered for one-click confirmation
        # instead of being refused or done silently.
        needs_confirmation = any(s.requires_confirmation for s in steps) or (not explicit_request and implicit_confirmable(steps))
        return ExecutionPlan(request_id=request_id, primary_intent=primary_intent, steps=steps,
                             explicit_request=explicit_request, requires_confirmation=needs_confirmation,
                             unavailable_agents=unavailable,
                             status="REQUIRES_CONFIRMATION" if needs_confirmation else "READY")

    def revalidate(self, plan: ExecutionPlan) -> None:
        """Defensive re-check of a stored plan against the *current* registries (used before confirmation and execution)."""
        if not plan.steps or len(plan.steps) > self._settings.execution_max_steps:
            raise InvalidExecutionPlanError()
        ids = [s.step_id for s in plan.steps]
        if len(set(ids)) != len(ids):
            raise InvalidExecutionPlanError()
        _topological_order(ids, {s.step_id: s.depends_on for s in plan.steps})
        seen: set[str] = set()
        for step in plan.steps:
            if any(d not in seen for d in step.depends_on):
                raise InvalidExecutionPlanError()  # steps are stored in dependency order
            seen.add(step.step_id)
            self._agents.require(step.agent)
            spec = self._tools.get_action(step.agent, step.action)
            if spec.name != step.tool_name:
                raise ToolNotFoundError()
            validated = self._parse_input(spec, step.input)
            if spec.screen:
                spec.screen(validated)
            if spec.needs_confirmation(validated) != step.requires_confirmation:
                raise InvalidExecutionPlanError()
        implicit = not plan.explicit_request and implicit_confirmable(plan.steps)
        if plan.requires_confirmation != (any(s.requires_confirmation for s in plan.steps) or implicit):
            raise InvalidExecutionPlanError()

    # ------------------------------------------------------------------ internals
    def _build_step(self, draft: DraftStep, ids: dict[str, str], allowed: list[Intent]) -> ExecutionStep:
        self._agents.require(draft.agent)  # typed AGENT_NOT_FOUND / AGENT_DISABLED
        if draft.agent not in allowed:  # exists, but the user's request did not involve it: never reroute silently
            raise UnsupportedActionError()
        spec = self._tools.get_action(draft.agent, draft.action)
        raw: dict[str, str] = {}
        for item in draft.fields:
            name = item.name.strip()
            if name in raw:
                raise InvalidExecutionPlanError()
            raw[name] = item.value
        known = set(spec.input_model.model_fields.keys())
        for f in spec.input_model.model_fields.values():  # alternative names a field accepts (e.g. "budget" for a budget's category)
            choices = getattr(f.validation_alias, "choices", None)
            known.update(c for c in (choices or []) if isinstance(c, str))
        validated = self._parse_input(spec, {k: v for k, v in raw.items() if k in known})  # unknown fields are dropped
        if spec.screen:
            spec.screen(validated)  # refuse before the plan (and its inputs) is ever stored
        return ExecutionStep(
            step_id=ids[draft.ref], agent=draft.agent, action=spec.action.upper(), tool_name=spec.name,
            input=validated.model_dump(mode="json"), category=spec.category,
            requires_confirmation=spec.needs_confirmation(validated),
            depends_on=[ids[d] for d in dict.fromkeys(draft.depends_on)], description=spec.describe_step(validated))

    @staticmethod
    def _parse_input(spec: ToolSpec, raw: dict[str, Any]):
        try:
            return spec.input_model.model_validate(raw)
        except ValidationError as exc:
            errors = exc.errors()
            missing = [".".join(str(p) for p in e["loc"]) for e in errors if e["type"] == "missing"]
            if missing:
                raise MissingRequiredEntityError(
                    f"I need a bit more detail to do that: {', '.join(missing)}.",
                    details=[{"field": f, "message": "required", "action": spec.action} for f in missing]) from exc
            fields = [{"field": ".".join(str(p) for p in e["loc"]), "message": str(e["msg"]).removeprefix("Value error, ")}
                      for e in errors]
            # Cross-field problems have no field name: show their (value-free) message instead.
            reasons = [f["field"] or f["message"] for f in fields][:3]
            raise ToolValidationError(f"Some details look invalid: {'; '.join(reasons)}.", details=fields) from exc
