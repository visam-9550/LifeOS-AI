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
from app.core.config import Settings
from app.core.errors import (InvalidExecutionPlanError, MissingRequiredEntityError, ToolNotFoundError, ToolValidationError,
                             UnsupportedActionError)
from app.prompts.planning_prompt import PLANNING_SYSTEM_PROMPT, PLANNING_USER_TEMPLATE
from app.schemas.execution import DraftStep, ExecutionPlan, ExecutionStep, PlanDraft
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
        user_prompt = PLANNING_USER_TEMPLATE.format(
            now=user_context.get("now_utc") or utcnow().strftime("%Y-%m-%d %H:%M UTC"),
            timezone=user_context.get("timezone", "UTC"), agents=", ".join(i.value for i in executable),
            catalog=json.dumps(catalog, indent=1), summary=summary or "(none)", history=format_history(history),
            message=message)
        draft = await self._llm.structured(PlanDraft, [SystemMessage(content=PLANNING_SYSTEM_PROMPT),
                                                       HumanMessage(content=user_prompt)])
        return self.validate_draft(draft, primary_intent=intent.primary_intent, explicit_request=intent.requires_action,
                                   request_id=request_id, allowed=executable,
                                   unavailable=[i for i in specialists if i not in executable])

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
        needs_confirmation = any(s.requires_confirmation for s in steps)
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
        if plan.requires_confirmation != any(s.requires_confirmation for s in plan.steps):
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
        known = spec.input_model.model_fields.keys()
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
                    details=[{"field": f, "message": "required"} for f in missing]) from exc
            fields = [{"field": ".".join(str(p) for p in e["loc"]), "message": str(e["msg"]).removeprefix("Value error, ")}
                      for e in errors]
            # Cross-field problems have no field name: show their (value-free) message instead.
            reasons = [f["field"] or f["message"] for f in fields][:3]
            raise ToolValidationError(f"Some details look invalid: {'; '.join(reasons)}.", details=fields) from exc
