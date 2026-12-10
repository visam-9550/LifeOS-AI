"""Execution lifecycle: register -> authorize -> (confirm) -> run -> verify -> finalize.

All state changes are atomic compare-and-set transitions, so concurrent confirms/retries cannot run a plan twice.
A success is only ever reported from persisted, verified step results.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from bson import ObjectId

from app.agents.registry import AgentRegistry
from app.core.config import Settings
from app.core.errors import (AppError, ConfirmationExpiredError, ConfirmationRequiredError, ExecutionCancelledError,
                             ExecutionError, ExecutionNotFoundError, ExecutionStateError, InvalidExecutionPlanError)
from app.core.logging import audit
from app.models.execution import ExecutionRecord, PendingConfirmation
from app.repositories.confirmation_repository import ConfirmationRepository
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.execution_repository import ExecutionRepository
from app.repositories.message_repository import MessageRepository
from app.repositories.user_repository import UserRepository
from app.schemas.execution import (TERMINAL_STATES, ExecutionOut, ExecutionPlan, ExecutionState, StepOut, StepState)
from app.schemas.intent import Intent
from app.services.permission_service import PermissionService
from app.services.planning_service import PlanningService
from app.tools.executor import ToolExecutor, ToolOutcome
from app.tools.registry import ToolContext, ToolRegistry
from app.utils.redact import redact
from app.utils.time import utcnow

logger = logging.getLogger("lifeos.execution")
SKIPPED_MESSAGE = "Skipped because an earlier step did not complete."


@dataclass
class Verdict:
    state: str
    succeeded: int
    failed: int
    skipped: int
    error_code: str | None = None
    error_message: str | None = None


class ExecutionService:
    def __init__(self, *, settings: Settings, executions: ExecutionRepository, confirmations: ConfirmationRepository,
                 messages: MessageRepository, conversations: ConversationRepository, tools: ToolRegistry,
                 agents: AgentRegistry, permissions: PermissionService, executor: ToolExecutor,
                 planning: PlanningService, users: UserRepository) -> None:
        self._settings = settings
        self._executions = executions
        self._confirmations = confirmations
        self._messages = messages
        self._conversations = conversations
        self._tools = tools
        self._agents = agents
        self._permissions = permissions
        self._executor = executor
        self._planning = planning
        self._users = users

    # ------------------------------------------------------------------ reads
    async def get(self, user_id: ObjectId, execution_id: ObjectId) -> ExecutionRecord:
        record = await self._executions.get(user_id, execution_id)
        if record is None:  # also the answer for another user's execution: existence is never revealed
            raise ExecutionNotFoundError()
        return record

    async def list_page(self, user_id: ObjectId, *, page: int, page_size: int, conversation_id: ObjectId | None = None,
                        state: ExecutionState | None = None) -> tuple[list[ExecutionRecord], int]:
        return await self._executions.list_page(user_id, page=page, page_size=page_size,
                                                conversation_id=conversation_id, state=state)

    async def view(self, record: ExecutionRecord) -> ExecutionOut:
        confirmation = None
        if record.status == ExecutionState.AWAITING_CONFIRMATION.value:
            confirmation = await self._confirmations.get(record.user_id, record.id)
        return self._to_out(record, confirmation)

    # ------------------------------------------------------------------ planning-time lifecycle
    async def register(self, *, user_id: ObjectId, conversation_id: ObjectId, user_message_id: ObjectId,
                       plan: ExecutionPlan) -> ExecutionRecord:
        """Persist the validated plan and create the execution (idempotent per user message)."""
        plan = await self._bind(user_id, plan)
        record, created = await self._executions.create(
            user_id=user_id, conversation_id=conversation_id, user_message_id=user_message_id,
            intent=plan.primary_intent.value, plan=plan, plan_hash=plan.compute_hash(str(user_id)),
            state=ExecutionState.PLANNING)
        if created:
            audit("execution_created", user_id=str(user_id), execution_id=str(record.id),
                  conversation_id=str(conversation_id), steps=len(plan.steps), requires_confirmation=plan.requires_confirmation)
        return record

    async def _bind(self, user_id: ObjectId, plan: ExecutionPlan) -> ExecutionPlan:
        """Let tools that declare a `bind` hook resolve their input against current state before the plan is hashed (see ToolSpec.bind)."""
        steps = []
        changed = False
        for step in plan.steps:
            spec = self._tools.get_action(step.agent, step.action)
            if spec.bind is not None:
                bound = await spec.bind(user_id, self._planning._parse_input(spec, step.input), plan)
                step = step.model_copy(update={"input": bound.model_dump(mode="json"), "description": spec.describe_step(bound)})
                changed = True
            steps.append(step)
        return plan.model_copy(update={"steps": steps}) if changed else plan

    async def start_direct(self, user_id: ObjectId, plan: ExecutionPlan) -> ExecutionRecord:
        """Start an execution from a UI action (no chat message) through the SAME lifecycle: register (+bind) -> authorize -> confirmation.
        The execution gets a synthetic conversation/message id (equal to each other: that is how direct executions are recognised)."""
        marker = ObjectId()
        record = await self.register(user_id=user_id, conversation_id=marker, user_message_id=marker, plan=plan)
        return await self.authorize(user_id, record.id)

    async def record_planning_failure(self, *, user_id: ObjectId, conversation_id: ObjectId, user_message_id: ObjectId,
                                      intent: Intent, error: AppError) -> ExecutionRecord:
        record, _ = await self._executions.create(
            user_id=user_id, conversation_id=conversation_id, user_message_id=user_message_id, intent=intent.value,
            plan=None, plan_hash=None, state=ExecutionState.FAILED,
            error=self._error_doc(error))
        audit("execution_planning_failed", user_id=str(user_id), execution_id=str(record.id), error_code=error.code)
        return record

    async def authorize(self, user_id: ObjectId, execution_id: ObjectId) -> ExecutionRecord:
        """PLANNING -> AWAITING_CONFIRMATION | AUTHORIZED | FAILED."""
        record = await self.get(user_id, execution_id)
        if record.status != ExecutionState.PLANNING.value:
            return record
        plan = self._plan_of(record)
        try:
            self._planning.revalidate(plan)
            decision = await self._permissions.authorize_plan(user_id, plan)
        except ExecutionError as exc:
            await self._executions.transition(user_id, execution_id, [ExecutionState.PLANNING], ExecutionState.FAILED,
                                              {"error": self._error_doc(exc), "completed_at": utcnow()})
            audit("execution_denied", user_id=str(user_id), execution_id=str(execution_id), error_code=exc.code)
            return await self.get(user_id, execution_id)
        if decision.requires_confirmation:
            expires = utcnow() + timedelta(seconds=self._settings.execution_confirmation_ttl_seconds)
            await self._confirmations.create(user_id, execution_id, record.plan_hash or "", expires)
            await self._executions.transition(user_id, execution_id, [ExecutionState.PLANNING],
                                              ExecutionState.AWAITING_CONFIRMATION)
            audit("execution_awaiting_confirmation", user_id=str(user_id), execution_id=str(execution_id))
        else:
            await self._executions.transition(user_id, execution_id, [ExecutionState.PLANNING], ExecutionState.AUTHORIZED)
        return await self.get(user_id, execution_id)

    async def refresh_confirmation(self, user_id: ObjectId, execution_id: ObjectId) -> ExecutionRecord:
        """Make sure a pending confirmation is still live; expire the execution if it is not."""
        record = await self.get(user_id, execution_id)
        if record.status != ExecutionState.AWAITING_CONFIRMATION.value:
            return record
        confirmation = await self._confirmations.get(user_id, execution_id)
        if confirmation is None or confirmation.expires_at <= utcnow():
            return await self._expire(record)
        return record

    # ------------------------------------------------------------------ confirm / cancel (HTTP-driven)
    async def confirm(self, user_id: ObjectId, execution_id: ObjectId, plan_hash: str) -> ExecutionRecord:
        record = await self.get(user_id, execution_id)
        status = ExecutionState(record.status)
        if status is ExecutionState.CANCELLED:
            raise ExecutionCancelledError()
        if status is ExecutionState.EXPIRED:
            raise ConfirmationExpiredError()
        if status is not ExecutionState.AWAITING_CONFIRMATION:
            if status in TERMINAL_STATES or status in (ExecutionState.RUNNING, ExecutionState.AUTHORIZED):
                return record  # idempotent: an already-confirmed execution is never started a second time
            raise ExecutionStateError()
        confirmation = await self._confirmations.get(user_id, execution_id)
        now = utcnow()
        if confirmation is None or confirmation.expires_at <= now:
            await self._expire(record)
            raise ConfirmationExpiredError()
        plan = self._plan_of(record)
        if (plan_hash != record.plan_hash or plan.compute_hash(str(user_id)) != record.plan_hash
                or confirmation.plan_hash != record.plan_hash):
            raise ConfirmationRequiredError("That confirmation does not match this operation. Please review it again.")
        self._planning.revalidate(plan)  # registries/settings may have changed since the request was made
        if not await self._confirmations.confirm(user_id, execution_id, plan_hash, now):
            return await self.get(user_id, execution_id)  # lost a race (expired, cancelled or confirmed concurrently)
        if not await self._executions.transition(user_id, execution_id, [ExecutionState.AWAITING_CONFIRMATION],
                                                 ExecutionState.AUTHORIZED):
            return await self.get(user_id, execution_id)
        audit("execution_confirmed", user_id=str(user_id), execution_id=str(execution_id))
        record = await self.run_to_completion(user_id, execution_id)
        await self._post_outcome(record)
        return record

    async def cancel(self, user_id: ObjectId, execution_id: ObjectId) -> ExecutionRecord:
        record = await self.get(user_id, execution_id)
        status = ExecutionState(record.status)
        if status is ExecutionState.CANCELLED:
            return record
        if status not in (ExecutionState.PLANNING, ExecutionState.AWAITING_CONFIRMATION, ExecutionState.AUTHORIZED):
            raise ExecutionStateError("This operation can no longer be cancelled.")
        if not await self._executions.transition(user_id, execution_id, [status], ExecutionState.CANCELLED,
                                                 {"completed_at": utcnow()}):
            raise ExecutionStateError("This operation can no longer be cancelled.")
        await self._confirmations.close(user_id, execution_id, "cancelled")
        audit("execution_cancelled", user_id=str(user_id), execution_id=str(execution_id))
        record = await self.get(user_id, execution_id)
        await self._post_outcome(record)
        return record

    # ------------------------------------------------------------------ run / verify / finalize
    async def run_to_completion(self, user_id: ObjectId, execution_id: ObjectId) -> ExecutionRecord:
        await self.execute(user_id, execution_id)
        verdict = await self.verify(user_id, execution_id)
        return await self.finalize(user_id, execution_id, verdict)

    async def execute(self, user_id: ObjectId, execution_id: ObjectId) -> ExecutionRecord:
        """AUTHORIZED -> RUNNING and run each step in dependency order. A step runs at most once (tool claim)."""
        if not await self._executions.transition(user_id, execution_id, [ExecutionState.AUTHORIZED],
                                                 ExecutionState.RUNNING, {"started_at": utcnow()}):
            return await self.get(user_id, execution_id)  # not ours to run (already running/finished/cancelled)
        record = await self.get(user_id, execution_id)
        plan = self._plan_of(record)
        owner = await self._users.get_by_id(user_id)
        timezone_name = owner.preferences.timezone if owner else "UTC"
        blocked: set[str] = set()
        try:
            for step in plan.steps:
                if blocked & set(step.depends_on):
                    blocked.add(step.step_id)
                    await self._finish_step(record, step.step_id, StepState.SKIPPED, error_code="dependency_failed",
                                            error_message=SKIPPED_MESSAGE)
                    continue
                outcome = await self._run_step(record, step, timezone_name)
                if not outcome.ok:
                    blocked.add(step.step_id)
                await self._finish_step(
                    record, step.step_id, StepState.SUCCEEDED if outcome.ok else StepState.FAILED, outcome=outcome)
                audit("execution_step", user_id=str(user_id), execution_id=str(execution_id), step_id=step.step_id,
                      agent=step.agent.value, action=step.action, tool=step.tool_name, ok=outcome.ok,
                      attempts=outcome.attempts, latency_ms=outcome.latency_ms, reused=outcome.reused,
                      error_code=outcome.error_code)
        except Exception as exc:
            # Unexpected infrastructure failure mid-run (e.g. database): do not leave the execution RUNNING forever.
            logger.error("execution %s aborted: %s", execution_id, type(exc).__name__)
            try:
                await self._executions.transition(
                    user_id, execution_id, [ExecutionState.RUNNING], ExecutionState.FAILED,
                    {"error": {"code": "execution_failed", "message": "The operation was interrupted.",
                               "user_error": False}, "completed_at": utcnow()})
            except Exception:
                logger.exception("could not mark execution failed")
            raise
        return await self.get(user_id, execution_id)

    async def verify(self, user_id: ObjectId, execution_id: ObjectId) -> Verdict:
        """Check persisted step results (never trust in-memory success) and compute the final state."""
        record = await self.get(user_id, execution_id)
        if record.status != ExecutionState.RUNNING.value:
            return Verdict(record.status, *self._counts(record))
        for step_id in record.step_order:
            step = record.steps[step_id]
            if step.status == StepState.SUCCEEDED.value:
                try:
                    self._tools.get(step.tool_name).output_model.model_validate(step.output)
                except Exception:
                    await self._executions.update_step(
                        user_id, execution_id, step_id,
                        {"status": StepState.FAILED.value, "error_code": "verification_failed",
                         "error_message": "The result could not be verified.", "summary": None},
                        only_in=[ExecutionState.RUNNING])
            elif step.status in (StepState.PENDING.value, StepState.RUNNING.value):
                await self._executions.update_step(
                    user_id, execution_id, step_id,
                    {"status": StepState.FAILED.value, "error_code": "step_not_completed",
                     "error_message": "This step did not finish."}, only_in=[ExecutionState.RUNNING])
        record = await self.get(user_id, execution_id)
        succeeded, failed, skipped = self._counts(record)
        first_error = next((record.steps[s] for s in record.step_order
                            if record.steps[s].status == StepState.FAILED.value), None)
        if failed == 0 and skipped == 0 and succeeded == len(record.step_order):
            state = ExecutionState.COMPLETED
        elif succeeded > 0:
            state = ExecutionState.PARTIALLY_COMPLETED
        else:
            state = ExecutionState.FAILED
        return Verdict(state.value, succeeded, failed, skipped, first_error.error_code if first_error else None,
                       first_error.error_message if first_error else None)

    async def finalize(self, user_id: ObjectId, execution_id: ObjectId, verdict: Verdict | dict[str, Any]) -> ExecutionRecord:
        verdict = Verdict(**verdict) if isinstance(verdict, dict) else verdict
        target = ExecutionState(verdict.state)
        record = await self.get(user_id, execution_id)
        if record.status == ExecutionState.RUNNING.value:
            error = None
            if target is not ExecutionState.COMPLETED:
                error = {"code": verdict.error_code or "execution_failed",
                         "message": verdict.error_message or "The operation did not complete.",
                         "user_error": False}
            await self._executions.transition(
                user_id, execution_id, [ExecutionState.RUNNING], target,
                {"completed_at": utcnow(), "error": error,
                 "result": {"succeeded": verdict.succeeded, "failed": verdict.failed, "skipped": verdict.skipped}})
            audit("execution_finished", user_id=str(user_id), execution_id=str(execution_id), status=target.value,
                  succeeded=verdict.succeeded, failed=verdict.failed, skipped=verdict.skipped,
                  error_code=verdict.error_code)
        return await self.get(user_id, execution_id)

    # ------------------------------------------------------------------ response text (deterministic, from verified facts)
    def render_message(self, record: ExecutionRecord, expires_at: datetime | None = None) -> str:
        status = ExecutionState(record.status)
        notes = self._unavailable_note(record)
        if status is ExecutionState.AWAITING_CONFIRMATION:
            lines = [f"- {s.description}" for s in self._steps_in_order(record)]
            expiry = f" This request expires at {expires_at:%H:%M} UTC." if expires_at else ""
            return ("Here is what I'm about to do. Nothing has been done yet:\n" + "\n".join(lines)
                    + f"\n\nPlease confirm or cancel.{expiry}" + notes)
        if status is ExecutionState.COMPLETED:
            done = self._steps_in_order(record)
            if len(done) == 1:  # one action: its result is the whole answer
                return (done[0].summary or done[0].description) + notes
            lines = [f"- {s.summary or s.description}" for s in done]
            return "All done:\n" + "\n".join(lines) + notes
        if status is ExecutionState.PARTIALLY_COMPLETED:
            parts = []
            done = [s for s in self._steps_in_order(record) if s.status == StepState.SUCCEEDED.value]
            bad = [s for s in self._steps_in_order(record) if s.status == StepState.FAILED.value]
            skipped = [s for s in self._steps_in_order(record) if s.status == StepState.SKIPPED.value]
            if done:
                parts.append("Completed:\n" + "\n".join(f"- {s.summary or s.description}" for s in done))
            if bad:
                parts.append("Could not complete:\n" + "\n".join(
                    f"- {s.description}: {s.error_message or 'failed'}" for s in bad))
            if skipped:
                parts.append("Skipped:\n" + "\n".join(f"- {s.description}" for s in skipped))
            return "\n\n".join(parts) + notes
        if status is ExecutionState.FAILED:
            reason = (record.error or {}).get("message") or "That didn't work."
            if (record.error or {}).get("code") == "authorization_failed" and "explicitly ask" in reason:
                # Not a failure: the user only mentioned something. Say nothing was changed and how to go ahead.
                what = "; ".join(s.description for s in self._steps_in_order(record)) if record.plan else "that"
                return (f"I haven't changed anything, because you only mentioned it. {what}\n\n"
                        "If you want me to go ahead, just say \"Yes, go ahead\".") + notes
            if any(s.error_message for s in record.steps.values()) and record.plan:
                extra = [f"- {s.description}: {s.error_message}" for s in self._steps_in_order(record)
                         if s.status == StepState.FAILED.value and s.error_message and s.error_message.strip() != reason.strip()]
                if extra:  # the step's own message adds something (it is not just the same error repeated)
                    reason += "\n" + "\n".join(extra)
            return f"I couldn't do that. {reason}" + notes
        if status is ExecutionState.CANCELLED:
            return "Cancelled. Nothing was changed."
        if status is ExecutionState.EXPIRED:
            return "That confirmation expired, so nothing was done. Ask me again if you'd like to proceed."
        return "This request is already being processed. Check its status in a moment."

    def chat_status(self, record: ExecutionRecord) -> str:
        """Value for ChatResponse.execution_status."""
        return {
            ExecutionState.AWAITING_CONFIRMATION.value: "awaiting_confirmation",
            ExecutionState.COMPLETED.value: "executed",
            ExecutionState.PARTIALLY_COMPLETED.value: "partially_executed",
            ExecutionState.CANCELLED.value: "execution_cancelled",
        }.get(record.status, "clarification_needed" if record.status == ExecutionState.FAILED.value and (
              (record.error or {}).get("code") in ("missing_required_entity", "ambiguous_reference", "ambiguous_category")
              # a detail the user gave doesn't fit (or one is missing) before anything ran: the reply asks for it, so it is a question
              or ((record.error or {}).get("code") == "tool_validation_failed" and not any(s.status == "SUCCEEDED" for s in record.steps.values()))
              or any(s.error_code in ("ambiguous_reference", "ambiguous_category") for s in record.steps.values()))
              else "execution_failed" if record.status in (ExecutionState.FAILED.value, ExecutionState.EXPIRED.value)
              else "execution_pending")

    # ------------------------------------------------------------------ internals
    async def _run_step(self, record: ExecutionRecord, step, timezone_name: str = "UTC") -> ToolOutcome:
        await self._executions.update_step(record.user_id, record.id, step.step_id,
                                           {"status": StepState.RUNNING.value, "started_at": utcnow()},
                                           only_in=[ExecutionState.RUNNING])
        try:
            fresh = await self.get(record.user_id, record.id)
            await self._permissions.authorize_run(fresh, step)  # authorization again, immediately before execution
            ctx = ToolContext(user_id=record.user_id, execution_id=record.id, conversation_id=record.conversation_id,
                              step_id=step.step_id, idempotency_key=f"{record.id}:{step.step_id}", now=utcnow(),
                              timezone=timezone_name)
            outcome = await self._executor.run(ctx, step)
            if outcome.ok and outcome.output is not None:
                problem = await self._agents.require(step.agent).verify(step, outcome.output)
                if problem:
                    return ToolOutcome(False, error_code="verification_failed", error_message=problem,
                                       attempts=outcome.attempts, latency_ms=outcome.latency_ms)
            return outcome
        except ExecutionError as exc:
            return ToolOutcome(False, error_code=exc.code, error_message=exc.message)

    async def _finish_step(self, record: ExecutionRecord, step_id: str, state: StepState, *,
                           outcome: ToolOutcome | None = None, error_code: str | None = None,
                           error_message: str | None = None) -> None:
        fields: dict[str, Any] = {"status": state.value, "completed_at": utcnow()}
        if outcome is not None:
            fields.update(output=outcome.output if outcome.ok else None, summary=outcome.summary if outcome.ok else None,
                          attempts=outcome.attempts, latency_ms=outcome.latency_ms,
                          error_code=outcome.error_code, error_message=outcome.error_message)
        else:
            fields.update(error_code=error_code, error_message=error_message)
        await self._executions.update_step(record.user_id, record.id, step_id, fields, only_in=[ExecutionState.RUNNING])

    async def _expire(self, record: ExecutionRecord) -> ExecutionRecord:
        if await self._executions.transition(record.user_id, record.id, [ExecutionState.AWAITING_CONFIRMATION],
                                             ExecutionState.EXPIRED, {"completed_at": utcnow()}):
            await self._confirmations.close(record.user_id, record.id, "expired")
            audit("execution_expired", user_id=str(record.user_id), execution_id=str(record.id))
        return await self.get(record.user_id, record.id)

    async def _post_outcome(self, record: ExecutionRecord) -> None:
        """Make confirm/cancel outcomes visible in the conversation. Never fails the request."""
        if record.conversation_id == record.user_message_id:
            return  # started from the UI (see start_direct): there is no conversation to post into
        try:
            text = self.render_message(record)
            out = self._to_out(record, None).model_dump(mode="json")
            await self._messages.create_execution_message(
                record.user_id, record.conversation_id, text,
                {"execution_status": self.chat_status(record), "execution": out, "execution_id": str(record.id)})
            await self._conversations.touch_after_message(record.user_id, record.conversation_id, text)
        except Exception:
            logger.exception("could not record execution outcome message")

    def _plan_of(self, record: ExecutionRecord) -> ExecutionPlan:
        if record.plan is None:
            raise InvalidExecutionPlanError()
        return ExecutionPlan.model_validate(record.plan)

    def _steps_in_order(self, record: ExecutionRecord):
        return [record.steps[s] for s in record.step_order if s in record.steps]

    @staticmethod
    def _counts(record: ExecutionRecord) -> tuple[int, int, int]:
        statuses = [s.status for s in record.steps.values()]
        return (statuses.count(StepState.SUCCEEDED.value), statuses.count(StepState.FAILED.value),
                statuses.count(StepState.SKIPPED.value))

    @staticmethod
    def _error_doc(exc: AppError) -> dict[str, Any]:
        return {"code": exc.code, "message": redact(exc.message), "user_error": bool(getattr(exc, "user_error", False)),
                "details": exc.details}

    def _unavailable_note(self, record: ExecutionRecord) -> str:
        if not record.plan:
            return ""
        names = [self._agents.config(Intent(a)).display_name for a in record.plan.get("unavailable_agents", [])]
        return (f"\n\nNot available yet, so not done: {', '.join(names)}.") if names else ""

    def _to_out(self, record: ExecutionRecord, confirmation: PendingConfirmation | None) -> ExecutionOut:
        plan_steps = {s["step_id"]: s for s in (record.plan or {}).get("steps", [])}
        steps = []
        for step_id in record.step_order:
            s, p = record.steps[step_id], plan_steps.get(step_id, {})
            steps.append(StepOut(
                step_id=step_id, agent=Intent(s.agent), action=s.action, description=s.description,
                status=StepState(s.status), requires_confirmation=bool(p.get("requires_confirmation")),
                depends_on=p.get("depends_on", []), input=p.get("input", {}), summary=s.summary,
                error_code=s.error_code, error_message=s.error_message))
        error = record.error or {}
        return ExecutionOut(
            id=str(record.id), conversation_id=str(record.conversation_id), user_message_id=str(record.user_message_id),
            intent=record.intent, status=ExecutionState(record.status), requires_confirmation=record.requires_confirmation,
            plan_hash=record.plan_hash, confirmation_expires_at=confirmation.expires_at if confirmation else None,
            steps=steps, error_code=error.get("code"), error_message=error.get("message"), created_at=record.created_at,
            started_at=record.started_at, completed_at=record.completed_at)


__all__ = ["ExecutionService", "Verdict"]
