"""Approved email sending, through Module 2's confirmation engine.

  request_send (UI button) or the SEND_EMAIL chat action  ->  plan registered; `bind` fixes the step to the draft's CONTENT HASH (recipients, subject, body,
  attachments, account) and the draft becomes PENDING_REVIEW  ->  Module 2 asks for confirmation (the plan hash covers that content hash)  ->  confirm  ->
  `deliver` runs: re-checks the hash, the draft's readiness and the account's authorisation, claims the draft (compare-and-set, so it can be sent at most once),
  calls the provider, and records the outcome from the provider's REAL answer:

     provider returned a message id               -> SENT
     provider refused (4xx, expired grant, scope)  -> FAILED   (nothing was sent: safe to review and try again)
     timeout / network / 5xx / anything unclear    -> UNKNOWN  (it MAY have been sent: never retried automatically; the user reconciles)

No path says "sent" without a provider message id, and the verify step of Module 2 rejects a send result that lacks one.
"""
import asyncio
from datetime import timedelta
from typing import Any

from bson import ObjectId

from app.core.errors import (EmailProviderUnavailableError, EmailRateLimitedError, EmailReauthRequiredError, EmailScopeError, EmailSendUnknownError, EmailStateError,
                             ExecutionError, RecordNotFoundError, ToolValidationError)
from app.core.logging import audit
from app.schemas.execution import ExecutionOut, ExecutionState
from app.schemas.intent import Intent
from app.schemas.execution import DraftField, DraftStep, PlanDraft
from app.schemas import mail_send as ms
from app.repositories.owned import OwnedRepository
from app.services.mail.account_service import AccountService
from app.services.mail.audit_log import MailAudit
from app.services.mail.draft_service import SENDABLE, DraftService, content_hash
from app.services.mail.search_service import SearchService
from app.services.refs import is_object_id
from app.tools.registry import ToolContext
from app.utils.time import utcnow

DEFINITE_FAILURES = (EmailReauthRequiredError, EmailScopeError, EmailRateLimitedError, EmailProviderUnavailableError, RecordNotFoundError, ToolValidationError)
STUCK_AFTER = timedelta(minutes=2)  # a draft left in SENDING this long had its worker die: treat the outcome as unknown
DRAFT_ACTIONS = {"DRAFT_EMAIL", "REPLY_EMAIL"}


def recipients_text(doc: dict[str, Any]) -> str:
    to = [a["email"] for a in doc["to"]]
    return ", ".join(to[:3]) + (f" and {len(to) - 3} more" if len(to) > 3 else "") + (f" (cc {len(doc['cc'])})" if doc["cc"] else "") + (f" (bcc {len(doc['bcc'])})" if doc["bcc"] else "")


def summary_text(doc: dict[str, Any]) -> str:
    n = len(doc.get("attachments", []))
    preview = " ".join(doc["body"].split())[:110]
    return (f"Send “{doc['subject'][:80]}” from {doc.get('account') or 'your account'} to {recipients_text(doc)}"
            + (f", with {n} attachment{'s' if n != 1 else ''}" if n else "") + f". It starts: “{preview}{'...' if len(' '.join(doc['body'].split())) > 110 else ''}”")


class SendService:
    def __init__(self, drafts: DraftService, repo: OwnedRepository, accounts: AccountService, search: SearchService, audit_log: MailAudit) -> None:
        self._drafts = drafts
        self._repo = repo
        self._accounts = accounts
        self._search = search
        self._audit = audit_log
        self._executions: Any = None
        self._planning: Any = None

    def attach(self, executions: Any, planning: Any) -> None:
        """Late wiring: the execution service is built after the tools (which need this service) are registered."""
        self._executions, self._planning = executions, planning

    async def _doc(self, user_id: ObjectId, ref: str) -> dict[str, Any]:
        doc = await self._repo.get(user_id, ObjectId(ref)) if is_object_id(ref) else None
        if doc is None:
            raise RecordNotFoundError("That draft was not found.")
        return doc

    async def _transition(self, user_id: ObjectId, doc_id: ObjectId, expect: dict[str, Any], fields: dict[str, Any]) -> bool:
        return await self._repo.set(user_id, doc_id, fields, expect=expect)

    # ------------------------------------------------------------------ plan-time: bind the step to the exact content
    async def bind(self, user_id: ObjectId, inp: ms.SendEmailIn, plan: Any) -> ms.SendEmailIn:
        if any(s.action in DRAFT_ACTIONS for s in plan.steps):
            raise ToolValidationError("I will write the draft first so you can read it. Ask me to send it once you have reviewed it.")
        if inp.draft.strip().lower() == "latest":
            rows = [d for d in await self._repo.list(user_id, {"status": {"$in": sorted(SENDABLE)}}, limit=1)]
            if not rows:
                raise ToolValidationError("There is no draft ready to send. Ask me to write one first.")
            doc = rows[0]
        else:
            doc = await self._doc(user_id, inp.draft)
        if doc["status"] not in SENDABLE:
            raise EmailStateError({"SENT": "That draft was already sent.", "SENDING": "That draft is being sent right now.", "UNKNOWN": "The outcome of sending that draft is unknown: check your Sent folder first.",
                                   "CANCELLED": "That draft was cancelled. Edit it to use it again."}.get(doc["status"], "That draft cannot be sent right now."))
        issues = [i for i in await self._drafts.issues(user_id, doc) if i.blocking]
        if issues:
            raise ToolValidationError("This draft is not ready to send: " + " ".join(i.message for i in issues))
        digest = content_hash(doc)
        if digest != doc["content_hash"]:  # the stored hash must describe the stored content
            raise EmailStateError("That draft is inconsistent. Open and save it again.")
        await self._transition(user_id, doc["_id"], {"content_hash": digest, "status": doc["status"]}, {"status": "PENDING_REVIEW", "review_hash": digest, "reviewed_at": utcnow()})
        return ms.SendEmailIn(draft=str(doc["_id"]), content_hash=digest, summary=summary_text(doc))

    # ------------------------------------------------------------------ run-time: the step itself
    async def deliver(self, ctx: ToolContext, inp: ms.SendEmailIn) -> ms.SendEmailOut:
        uid = ctx.user_id
        if not inp.content_hash:
            raise ToolValidationError("This send was not prepared for review, so nothing was sent.")
        doc = await self._doc(uid, inp.draft)
        send = doc.get("send") or {}
        if doc["status"] == "SENT" and send.get("execution_id") == str(ctx.execution_id) and send.get("provider_message_id"):
            return self._out(doc)  # the same confirmed step running again (a retry after a crash): report the real earlier result, never send twice
        if doc["status"] in ("SENT", "SENDING", "UNKNOWN"):
            raise EmailStateError("That draft was already sent or is being sent, so it was not sent again.")
        if content_hash(doc) != inp.content_hash or doc["content_hash"] != inp.content_hash:
            if doc["status"] == "PENDING_REVIEW":
                await self._transition(uid, doc["_id"], {"status": "PENDING_REVIEW"}, {"status": "GENERATED", "review_hash": None})
            raise ToolValidationError("This draft changed after you reviewed it, so nothing was sent. Review it again and confirm the new version.")
        if doc["status"] not in ("PENDING_REVIEW", "APPROVED"):
            raise EmailStateError("This draft was not put forward for sending, so nothing was sent.")
        blocking = [i for i in await self._drafts.issues(uid, doc) if i.blocking]
        if blocking:
            raise ToolValidationError("This draft is no longer ready to send: " + " ".join(i.message for i in blocking))
        account = await self._accounts.resolve(uid, str(doc["connection_id"]), need="compose")  # authorisation re-checked NOW, not at planning time
        payload = await self._drafts.payload(doc)  # attachments are loaded and verified before anything is claimed
        h = inp.content_hash
        if doc["status"] == "PENDING_REVIEW" and not await self._transition(uid, doc["_id"], {"status": "PENDING_REVIEW", "content_hash": h},
                                                                            {"status": "APPROVED", "approved_hash": h, "approved_at": utcnow()}):
            raise EmailStateError("That draft changed or was already handled, so nothing was sent.")
        if not await self._transition(uid, doc["_id"], {"status": "APPROVED", "content_hash": h},
                                      {"status": "SENDING", "execution_id": ctx.execution_id, "send": {"attempted_at": utcnow(), "execution_id": str(ctx.execution_id), "outcome": None}}):
            raise EmailStateError("That draft is already being sent, so it was not sent again.")  # the duplicate-send guard
        provider = self._search._provider()
        try:
            async with self._audit.track(uid, "send", account, draft_id=str(doc["_id"]), execution_id=str(ctx.execution_id)):
                result = await provider.send(account, payload)
            if not result.message_id:
                raise EmailSendUnknownError()
        except EmailSendUnknownError:
            await self._settle(uid, doc, "UNKNOWN", outcome="unknown", error="email_send_outcome_unknown")
            raise
        except DEFINITE_FAILURES as exc:
            await self._settle(uid, doc, "FAILED", outcome="failed", error=getattr(exc, "code", "failed"))
            raise
        except asyncio.CancelledError:
            await self._settle(uid, doc, "UNKNOWN", outcome="unknown", error="send_interrupted")  # cancelled mid-flight: it may have gone out
            raise
        except Exception as exc:  # noqa: BLE001  (anything unexpected after the request started: we cannot know)
            await self._settle(uid, doc, "UNKNOWN", outcome="unknown", error=type(exc).__name__)
            raise EmailSendUnknownError() from exc
        await self._settle(uid, doc, "SENT", outcome="sent", provider_message_id=result.message_id, thread_id=result.thread_id, sent_at=utcnow(), execution_id=str(ctx.execution_id))
        audit("email_sent", user_id=str(uid), draft_id=str(doc["_id"]), execution_id=str(ctx.execution_id), connection_id=str(doc["connection_id"]))
        return self._out(await self._doc(uid, str(doc["_id"])))

    async def _settle(self, user_id: ObjectId, doc: dict[str, Any], status: str, **send: Any) -> None:
        """Record the outcome. Shielded: it must complete even if the surrounding task is being cancelled."""
        prior = (await self._repo.get(user_id, doc["_id"]) or doc).get("send") or {}
        await asyncio.shield(self._repo.set(user_id, doc["_id"], {"status": status, "send": {**prior, **send, "settled_at": utcnow()}}))

    @staticmethod
    def _out(doc: dict[str, Any]) -> ms.SendEmailOut:
        send = doc["send"]
        return ms.SendEmailOut(draft_id=str(doc["_id"]), provider_message_id=send["provider_message_id"], thread_id=send.get("thread_id"), to=[a["email"] for a in doc["to"]],
                               subject=doc["subject"], account=doc.get("account") or "", sent_at=send["sent_at"])

    # ------------------------------------------------------------------ REST: request / confirm / cancel / reconcile
    async def request(self, user_id: ObjectId, draft_ref: str) -> ms.SendRequestOut:
        doc = await self._doc(user_id, draft_ref)
        if doc["status"] in ("SENT", "SENDING", "UNKNOWN"):
            raise EmailStateError("That draft was already sent, is being sent, or has an unknown outcome.")
        if doc["status"] == "CANCELLED":
            raise EmailStateError("That draft was cancelled. Edit it to use it again.")
        if doc.get("execution_id"):
            existing = await self._executions.refresh_confirmation(user_id, doc["execution_id"])
            if existing.status == ExecutionState.AWAITING_CONFIRMATION.value:
                if doc["status"] == "PENDING_REVIEW" and doc.get("review_hash") == doc["content_hash"]:
                    return await self._request_out(user_id, doc, existing)  # the same review is still open: do not start a second one
                await self._executions.cancel(user_id, existing.id)  # the draft changed since that review: it can never be confirmed now
        plan = self._planning.validate_draft(
            PlanDraft(steps=[DraftStep(ref="s1", agent=Intent.EMAIL, action="SEND_EMAIL", fields=[DraftField(name="draft", value=str(doc["_id"]))])]),
            primary_intent=Intent.EMAIL, explicit_request=True, request_id=str(ObjectId()), allowed=[Intent.EMAIL], unavailable=[])
        record = await self._executions.start_direct(user_id, plan)
        await self._repo.set(user_id, doc["_id"], {"execution_id": record.id})
        return await self._request_out(user_id, await self._doc(user_id, draft_ref), record)

    async def _request_out(self, user_id: ObjectId, doc: dict[str, Any], record: Any) -> ms.SendRequestOut:
        view: ExecutionOut = await self._executions.view(record)
        return ms.SendRequestOut(draft=await self._drafts.view(user_id, doc), execution=view, plan_hash=view.plan_hash,
                                 summary=view.steps[0].description if view.steps else "")

    async def confirm(self, user_id: ObjectId, draft_ref: str, execution_id: str, plan_hash: str) -> ms.ConfirmSendOut:
        doc = await self._doc(user_id, draft_ref)
        if not is_object_id(execution_id) or doc.get("execution_id") != ObjectId(execution_id):
            raise ToolValidationError("That confirmation does not belong to this draft. Review the draft and start sending again.")
        record = await self._executions.confirm(user_id, ObjectId(execution_id), plan_hash)  # Module 2: hash check, expiry, idempotency, run, verify
        fresh = await self._doc(user_id, draft_ref)
        view = await self._executions.view(record)
        outcome = {"SENT": "sent", "UNKNOWN": "unknown", "FAILED": "failed"}.get(fresh["status"], "not_sent")  # not_sent: refused BEFORE the provider was ever called
        messages = {"sent": f"Sent. {recipients_text(fresh)} will receive it; your email provider confirmed it.",
                    "unknown": "The send request may or may not have gone through. It was NOT retried. Check your Sent folder, or use reconcile.",
                    "failed": "It was not sent: " + ((fresh.get("send") or {}).get("error_code") or (view.error_message or "the operation failed")) + ". You can review and try again.",
                    "not_sent": "Nothing was sent. " + (view.error_message or "The send did not run.") + " You can review the draft and try again."}
        return ms.ConfirmSendOut(draft=await self._drafts.view(user_id, fresh), execution=view, outcome=outcome, message=messages[outcome])

    async def cancel(self, user_id: ObjectId, draft_ref: str) -> dict[str, Any]:
        doc = await self._doc(user_id, draft_ref)
        if doc["status"] in ("SENDING", "SENT", "UNKNOWN"):
            raise EmailStateError("That draft is being sent, was sent, or has an unknown outcome, so it cannot be cancelled.")
        if doc.get("execution_id") and self._executions is not None:
            try:
                rec = await self._executions.get(user_id, doc["execution_id"])
                if rec.status == ExecutionState.AWAITING_CONFIRMATION.value:
                    await self._executions.cancel(user_id, rec.id)
            except ExecutionError:
                pass
        await self._repo.set(user_id, doc["_id"], {"status": "CANCELLED", "review_hash": None, "approved_hash": None})
        return await self._doc(user_id, draft_ref)

    async def reconcile(self, user_id: ObjectId, draft_ref: str) -> ms.ReconcileOut:
        """Ask the provider whether a message with this draft's Message-ID is in Sent mail. Resolves UNKNOWN (and drafts stuck in SENDING) honestly."""
        doc = await self._doc(user_id, draft_ref)
        send = doc.get("send") or {}
        stuck = doc["status"] == "SENDING" and send.get("attempted_at") and utcnow() - send["attempted_at"] > STUCK_AFTER
        if doc["status"] not in ("UNKNOWN",) and not stuck:
            raise EmailStateError("Only a draft whose outcome is unknown can be reconciled.")
        account = await self._accounts.resolve(user_id, str(doc["connection_id"]))
        async with self._audit.track(user_id, "reconcile", account, draft_id=str(doc["_id"])):
            found = await self._search._provider().find_sent(account, doc["client_message_id"])
        if found:
            await self._repo.set(user_id, doc["_id"], {"status": "SENT", "send": {**send, "outcome": "sent", "provider_message_id": found.message_id, "thread_id": found.thread_id,
                                                                                   "sent_at": send.get("sent_at") or utcnow(), "reconciled": True}})
            return ms.ReconcileOut(draft=await self._drafts.view(user_id, await self._doc(user_id, draft_ref)), found=True,
                                   message="Found in your Sent mail: it was delivered. The draft is now marked as sent.")
        if stuck:
            await self._repo.set(user_id, doc["_id"], {"status": "UNKNOWN", "send": {**send, "outcome": "unknown"}})
        return ms.ReconcileOut(draft=await self._drafts.view(user_id, await self._doc(user_id, draft_ref)), found=False,
                               message="Not found in your Sent mail. That is not proof it was not sent (the provider can take a moment). Check your Sent folder; if you are sure it was not sent, mark it as not sent.")

    async def mark_unsent(self, user_id: ObjectId, draft_ref: str) -> dict[str, Any]:
        """The user's own decision that an UNKNOWN send did not happen. It re-opens the draft for review; it can cause a duplicate if they are wrong."""
        doc = await self._doc(user_id, draft_ref)
        if doc["status"] != "UNKNOWN":
            raise EmailStateError("Only a draft with an unknown outcome can be marked as not sent.")
        await self._repo.set(user_id, doc["_id"], {"status": "FAILED", "send": {**(doc.get("send") or {}), "outcome": "failed", "marked_unsent_by_user": True}, "review_hash": None},
                             expect={"status": "UNKNOWN"})
        audit("email_marked_unsent", user_id=str(user_id), draft_id=str(doc["_id"]))
        return await self._doc(user_id, draft_ref)
