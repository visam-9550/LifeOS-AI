"""Permission and confirmation policy.

Intent classification is NOT authorization. Only this service decides whether a plan may run, whether it needs the
user's explicit confirmation, and whether a specific step may start *right now* (re-checked immediately before execution).

Categories: A read (auth + ownership) | B reversible internal write (only if the user explicitly asked)
            | C external/consequential (always explicit confirmation).
"""
from dataclasses import dataclass

from app.agents.registry import AgentRegistry
from app.core.errors import (AuthorizationFailedError, ConfirmationRequiredError, ExecutionStateError,
                             ProviderNotConnectedError, ToolNotFoundError)
from app.models.execution import ExecutionRecord
from app.repositories.confirmation_repository import ConfirmationRepository
from app.repositories.user_repository import UserRepository
from app.schemas.execution import ExecutionPlan, ExecutionState, ExecutionStep, PermissionCategory
from app.tools.providers import ProviderStatus
from app.services.planning_service import implicit_confirmable
from app.tools.registry import ToolRegistry


@dataclass(frozen=True)
class PlanDecision:
    requires_confirmation: bool


class PermissionService:
    def __init__(self, *, tools: ToolRegistry, agents: AgentRegistry, users: UserRepository,
                 confirmations: ConfirmationRepository, providers: ProviderStatus) -> None:
        self._tools = tools
        self._agents = agents
        self._users = users
        self._confirmations = confirmations
        self._providers = providers

    async def authorize_plan(self, user_id, plan: ExecutionPlan) -> PlanDecision:
        """Planning-time decision. Raises a typed ExecutionError if the plan must not run at all."""
        requires = False
        for step in plan.steps:
            self._agents.require(step.agent)
            spec = self._tools.get_action(step.agent, step.action)
            implicit = spec.category is not PermissionCategory.READ and not plan.explicit_request
            if implicit and not (plan.requires_confirmation and implicit_confirmable(plan.steps)):
                raise AuthorizationFailedError("I only make changes when you explicitly ask me to.")
            if step.requires_confirmation or implicit:
                requires = True
                # Don't ask the user to approve something that cannot run.
                if spec.requires_provider and not await self._providers.is_connected(user_id, spec.requires_provider):
                    raise ProviderNotConnectedError(f"{spec.requires_provider.capitalize()} is not connected to your account.")
        return PlanDecision(requires_confirmation=requires or plan.requires_confirmation)

    async def authorize_run(self, record: ExecutionRecord, step: ExecutionStep) -> None:
        """Re-check everything immediately before a step runs. Raises ExecutionError; the caller records it on the step."""
        if record.status != ExecutionState.RUNNING.value or record.plan is None:
            raise ExecutionStateError()
        user = await self._users.get_by_id(record.user_id)
        if not user or not user.is_active:
            raise AuthorizationFailedError()
        plan = ExecutionPlan.model_validate(record.plan)
        if plan.compute_hash(str(record.user_id)) != record.plan_hash:  # stored plan was altered after approval
            raise AuthorizationFailedError("The plan changed after it was approved, so it was not run.")
        self._agents.require(step.agent)
        spec = self._tools.get_action(step.agent, step.action)
        if spec.name != step.tool_name or step.step_id not in {s.step_id for s in plan.steps}:
            raise ToolNotFoundError()
        if spec.category is not PermissionCategory.READ and not plan.explicit_request and not (plan.requires_confirmation and implicit_confirmable(plan.steps)):
            raise AuthorizationFailedError("I only make changes when you explicitly ask me to.")
        if plan.requires_confirmation:
            confirmation = await self._confirmations.get(record.user_id, record.id)
            if (confirmation is None or confirmation.status != "confirmed" or confirmation.plan_hash != record.plan_hash):
                raise ConfirmationRequiredError()
