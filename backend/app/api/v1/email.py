"""Email: accounts and OAuth. (Search, threads, drafts and sending are added in later phases of the same router.)"""
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from fastapi.responses import RedirectResponse

from app.api.v1.finance import build
from app.core.errors import AppError, ToolValidationError
from app.core.logging import audit
from app.dependencies.auth import current_user, get_container, rate_limit_by_user
from app.dependencies.container import Container
from app.mail.oauth import safe_return_to
from app.mail.providers.base import SearchQuery
from app.models.user import User
from app.schemas import mail as m
from app.schemas import mail_analysis as an
from app.schemas import mail_drafts as dr
from app.schemas import mail_extras as ex
from app.schemas import mail_priority as pr
from app.schemas import mail_read as r
from app.schemas import mail_send as sd
from app.services.mail.action_service import ActionService
from app.services.mail.search_service import message_out, summary_out

router = APIRouter(prefix="/email", tags=["email"])


@router.get("/accounts", response_model=m.AccountListOut)
async def list_accounts(user: User = Depends(current_user), container: Container = Depends(get_container)) -> m.AccountListOut:
    mail = container.mail
    docs = await mail.accounts.list_accounts(user.id)
    return m.AccountListOut(items=[mail.accounts.view(d) for d in docs], configured=mail.accounts.configured(), providers=mail.registry.names(),
                            max_accounts=container.settings.email_max_accounts)


@router.get("/oauth/gmail/authorize", response_model=m.AuthorizeOut)
async def authorize_gmail(access: Literal["read", "read_write"] = Query("read_write"), return_to: str | None = Query(None, max_length=200),
                          login_hint: str | None = Query(None, max_length=200), user: User = Depends(current_user),
                          container: Container = Depends(get_container)) -> m.AuthorizeOut:
    """Starts the Google sign-in. `access=read` connects without permission to draft or send."""
    url = await container.mail.accounts.authorize(user.id, "gmail", access=access, return_to=return_to, login_hint=login_hint)
    return m.AuthorizeOut(authorization_url=url)


@router.get("/oauth/gmail/callback", include_in_schema=False)
async def gmail_callback(request: Request, code: str | None = Query(None, max_length=2000), state: str | None = Query(None, max_length=200),
                         error: str | None = Query(None, max_length=100), container: Container = Depends(get_container)) -> RedirectResponse:
    """Google redirects the BROWSER here. The logged-in session must be the one that started the flow; the outcome is reported by redirecting
    to the app with a short code (never a token, never Google's raw error text)."""
    base = container.settings.cors_origins[0].rstrip("/")

    def back(path: str, **params: str) -> RedirectResponse:
        query = "&".join(f"{k}={v}" for k, v in params.items())
        target = safe_return_to(path)
        return RedirectResponse(f"{base}{target}{'&' if '?' in target else '?'}{query}", status_code=302)

    try:
        user = await current_user(request, container)
    except AppError:
        return back("/email", error="session_expired")
    origin = await container.mail.accounts.return_to_for(user.id, state) or "/email"  # a failed Calendar sign-in goes back to /calendar
    if error or not code or not state:
        audit("email_oauth_denied", user_id=str(user.id), reason=("user_denied" if error == "access_denied" else "incomplete"))
        return back(origin, error="access_denied" if error == "access_denied" else "incomplete")
    try:
        _, return_to = await container.mail.accounts.complete(user.id, "gmail", code=code, state=state)
    except AppError as exc:
        return back(origin, error=exc.code)
    return back(return_to, connected="1")


@router.delete("/accounts/{account_id}", status_code=204)
async def disconnect_account(account_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> Response:
    await container.mail.accounts.disconnect(user.id, account_id)
    return Response(status_code=204)


PROVIDER = [Depends(rate_limit_by_user("execution"))]  # every route that calls the mail provider


# ---------------------------------------------------------------- search and retrieval
@router.get("/search", response_model=r.SearchOut, dependencies=PROVIDER)
async def search_email(q: str | None = Query(None, max_length=200), sender: str | None = Query(None, max_length=200),
                       recipient: str | None = Query(None, max_length=200), subject: str | None = Query(None, max_length=200),
                       after: str | None = Query(None, max_length=10), before: str | None = Query(None, max_length=10),
                       unread: bool | None = None, starred: bool | None = None, has_attachment: bool | None = None,
                       folder: Literal["inbox", "sent", "drafts", "anywhere"] = "anywhere", page_size: int = Query(20, ge=1, le=50),
                       page_token: str | None = Query(None, max_length=500, pattern=r"^[A-Za-z0-9_\-=.]+$"), account_id: str | None = Query(None, max_length=40),
                       user: User = Depends(current_user), container: Container = Depends(get_container)) -> r.SearchOut:
    """One page of results per call (never the whole mailbox). Use `next_page_token` for the next page."""
    query = build(SearchQuery, text=q, sender=sender, recipient=recipient, subject=subject, after=after, before=before, unread=unread, starred=starred,
                  has_attachment=has_attachment, folder=folder, page_size=page_size, page_token=page_token)
    account, page = await container.mail.search.search(user.id, query, account_id)
    echoed = {k: v for k, v in query.model_dump().items() if v not in (None, "anywhere") and k not in ("page_token",)}
    return r.SearchOut(account=account.email, items=[summary_out(s) for s in page.items], next_page_token=page.next_page_token,
                       estimated_total=page.estimated_total, query=echoed)


@router.get("/messages/{message_id}", response_model=r.MessageOut, dependencies=PROVIDER)
async def get_message(message_id: str, account_id: str | None = Query(None, max_length=40), user: User = Depends(current_user),
                      container: Container = Depends(get_container)) -> r.MessageOut:
    _, message = await container.mail.search.get_message(user.id, message_id, account_id)
    return message_out(message)


@router.get("/threads/{thread_id}", response_model=r.ThreadOut, dependencies=PROVIDER)
async def get_thread(thread_id: str, account_id: str | None = Query(None, max_length=40), user: User = Depends(current_user),
                     container: Container = Depends(get_container)) -> r.ThreadOut:
    account, thread = await container.mail.search.get_thread(user.id, thread_id, account_id)
    return r.ThreadOut(id=thread.id, account=account.email, messages=[message_out(x) for x in thread.messages], truncated=thread.truncated)


@router.get("/counts", response_model=ex.MailCountsOut, dependencies=PROVIDER)
async def mail_counts(account_id: str | None = Query(None, max_length=40), refresh: bool = False, user: User = Depends(current_user),
                      container: Container = Depends(get_container)) -> ex.MailCountsOut:
    """Numbers for the folders and tabs. Reads no mail content; an unknown number is null."""
    return await container.mail.counts.counts(user.id, account_id, refresh_follow_ups=refresh)


@router.get("/history", response_model=r.HistoryOut)
async def history(limit: int = Query(50, ge=1, le=100), action: str | None = Query(None, max_length=40), user: User = Depends(current_user),
                  container: Container = Depends(get_container)) -> r.HistoryOut:
    rows = await container.mail.audit_log.history(user.id, limit=limit, action=action)
    return r.HistoryOut(items=[r.HistoryItem(id=str(x["_id"]), action=x["action"], status=x["status"], account=x.get("account"), error_category=x.get("error_category"),
                                             latency_ms=x.get("latency_ms", 0), created_at=x["created_at"], message_id=x.get("message_id"), thread_id=x.get("thread_id"),
                                             draft_id=x.get("draft_id"), execution_id=x.get("execution_id")) for x in rows])


# ---------------------------------------------------------------- summaries, classification, actions
@router.post("/threads/{thread_id}/summarize", response_model=an.SummaryOut, dependencies=PROVIDER)
async def summarize_thread(thread_id: str, payload: an.SummarizeIn | None = None, user: User = Depends(current_user),
                           container: Container = Depends(get_container)) -> an.SummaryOut:
    body = payload or an.SummarizeIn()
    return await container.mail.threads.summarize(user.id, thread_id, body.account_id, refresh=body.refresh)


@router.post("/classify", response_model=an.ClassifyOut, dependencies=PROVIDER)
async def classify_email(payload: an.ClassifyIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> an.ClassifyOut:
    _, items = await container.mail.classifier.classify(user.id, payload.message_ids, payload.account_id)
    return an.ClassifyOut(items=items, categories=container.mail.classifier.categories())


@router.get("/important", response_model=an.ImportantOut, dependencies=PROVIDER)
async def important_email(days: int = Query(7, ge=1, le=30), limit: int = Query(10, ge=1, le=30), account_id: str | None = Query(None, max_length=40),
                          user: User = Depends(current_user), container: Container = Depends(get_container)) -> an.ImportantOut:
    account, items, scanned, more = await container.mail.classifier.important(user.id, days=days, limit=limit, account_hint=account_id)
    return an.ImportantOut(account=account.email, items=items, scanned=scanned, more_exist=more)


# ---------------------------------------------------------------- personalised important mail (settings, analysis, dashboard data, feedback)
@router.get("/priority/preferences", response_model=pr.PreferencesOut, dependencies=PROVIDER)
async def get_priority_preferences(account_id: str | None = Query(None, max_length=40), user: User = Depends(current_user),
                                   container: Container = Depends(get_container)) -> pr.PreferencesOut:
    return await container.mail.priority.get_preferences(user.id, account_id)


@router.put("/priority/preferences", response_model=pr.PreferencesOut, dependencies=PROVIDER)
async def save_priority_preferences(payload: pr.PreferencesIn, account_id: str | None = Query(None, max_length=40), user: User = Depends(current_user),
                                    container: Container = Depends(get_container)) -> pr.PreferencesOut:
    return await container.mail.priority.save_preferences(user.id, payload, account_id)


@router.post("/priority/analyze", response_model=pr.PriorityListOut, dependencies=PROVIDER)
async def analyze_priority(payload: pr.AnalyzeIn | None = None, user: User = Depends(current_user), container: Container = Depends(get_container)) -> pr.PriorityListOut:
    """Rates recent inbox mail against YOUR settings. Reads mail, stores short verdicts (never the body), changes nothing in the mailbox."""
    return await container.mail.priority.analyze(user.id, payload or pr.AnalyzeIn())


@router.get("/priority/results", response_model=pr.PriorityListOut, dependencies=PROVIDER)
async def priority_results(days: int = Query(14, ge=1, le=90), include_dismissed: bool = False, account_id: str | None = Query(None, max_length=40),
                           user: User = Depends(current_user), container: Container = Depends(get_container)) -> pr.PriorityListOut:
    return await container.mail.priority.results(user.id, account_id, days=days, include_dismissed=include_dismissed)


@router.post("/priority/feedback", response_model=pr.FeedbackOut, dependencies=PROVIDER)
async def priority_feedback(payload: pr.FeedbackIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> pr.FeedbackOut:
    return await container.mail.priority.feedback(user.id, payload)


@router.delete("/priority/learned", response_model=pr.PreferencesOut, dependencies=PROVIDER)
async def forget_learned(kind: Literal["sender", "category"] | None = None, key: str | None = Query(None, max_length=120), account_id: str | None = Query(None, max_length=40),
                         user: User = Depends(current_user), container: Container = Depends(get_container)) -> pr.PreferencesOut:
    """With `kind` and `key`: stop using one learned item. Without them: forget everything learned (your own settings are untouched)."""
    return await container.mail.priority.forget_learned(user.id, account_id, kind=kind, key=key)


@router.post("/extract-actions", response_model=an.ActionListOut, dependencies=PROVIDER)
async def extract_actions(payload: an.ExtractActionsIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> an.ActionListOut:
    rows, new, dropped, skipped = await container.mail.actions.extract_checked(user.id, payload.thread_id, payload.account_id, force=not payload.auto)
    return an.ActionListOut(items=[ActionService.view(x) for x in rows], thread_id=payload.thread_id, new=new, dropped_unsupported=dropped, already_checked=skipped)


@router.post("/action-items/scan", response_model=an.ActionScanOut, dependencies=PROVIDER)
async def scan_action_items(payload: an.ActionScanIn | None = None, user: User = Depends(current_user), container: Container = Depends(get_container)) -> an.ActionScanOut:
    """Automatic action items: checks recent inbox conversations that have an email not checked before. Run again while `remaining` > 0."""
    body = payload or an.ActionScanIn()
    return await container.mail.actions.scan(user.id, days=body.days, limit=body.limit, account_hint=body.account_id)


@router.get("/action-items", response_model=an.ActionListOut)
async def list_action_items(status: Literal["open", "converted", "dismissed"] | None = None, thread_id: str | None = Query(None, max_length=128),
                            user: User = Depends(current_user), container: Container = Depends(get_container)) -> an.ActionListOut:
    rows = await container.mail.actions.list_items(user.id, status=status, thread_id=thread_id)
    return an.ActionListOut(items=[ActionService.view(x) for x in rows], thread_id=thread_id)


@router.post("/action-items/{item_id}/dismiss", response_model=an.ActionItemOut)
async def dismiss_action_item(item_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> an.ActionItemOut:
    return ActionService.view(await container.mail.actions.dismiss(user.id, item_id))


@router.post("/action-items/{item_id}/to-task", response_model=an.ConvertedOut, status_code=201)
async def action_item_to_task(item_id: str, payload: an.ConvertTaskIn | None = None, user: User = Depends(current_user),
                              container: Container = Depends(get_container)) -> an.ConvertedOut:
    body = payload or an.ConvertTaskIn()
    item, task = await container.mail.actions.to_task(user.id, item_id, due_date=body.due_date, priority=body.priority)
    return an.ConvertedOut(item=ActionService.view(item), created={"kind": "task", "id": str(task.id), "title": task.title})


@router.post("/action-items/{item_id}/to-reminder", response_model=an.ConvertedOut, status_code=201)
async def action_item_to_reminder(item_id: str, payload: an.ConvertReminderIn, user: User = Depends(current_user),
                                  container: Container = Depends(get_container)) -> an.ConvertedOut:
    item, reminder = await container.mail.actions.to_reminder(user.id, item_id, remind_at=payload.remind_at)
    return an.ConvertedOut(item=ActionService.view(item), created={"kind": "reminder", "id": str(reminder.id)})


@router.post("/action-items/{item_id}/to-event", response_model=an.ConvertedOut, status_code=201)
async def action_item_to_event(item_id: str, payload: an.ConvertEventIn | None = None, user: User = Depends(current_user),
                               container: Container = Depends(get_container)) -> an.ConvertedOut:
    body = payload or an.ConvertEventIn()
    item, event = await container.mail.actions.to_event(user.id, item_id, start=body.start, end=body.end, duration_minutes=body.duration_minutes, calendar=body.calendar)
    return an.ConvertedOut(item=ActionService.view(item), created={"kind": "event", "id": event.id, "calendar_id": event.calendar_id, "title": event.title,
                                                                   "when": event.when, "link": event.html_link}, note="Created because you asked. It is now in your Google Calendar.")


# ---------------------------------------------------------------- drafts
@router.post("/drafts", response_model=dr.DraftOut, status_code=201)
async def create_draft(payload: dr.DraftCreateIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> dr.DraftOut:
    svc = container.mail.drafts
    return await svc.view(user.id, await svc.create_manual(user.id, payload))


@router.post("/drafts/generate", response_model=dr.DraftOut, status_code=201, dependencies=PROVIDER)
async def generate_draft(payload: dr.DraftGenerateIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> dr.DraftOut:
    """AI writes the BODY. Recipients come from you (new email) or from the real conversation (reply, follow-up). Nothing is sent."""
    svc = container.mail.drafts
    return await svc.view(user.id, await svc.generate(user.id, payload))


@router.get("/drafts", response_model=dr.DraftListOut)
async def list_drafts(status: Literal["GENERATED", "PENDING_REVIEW", "APPROVED", "SENDING", "SENT", "FAILED", "CANCELLED", "UNKNOWN"] | None = None,
                      user: User = Depends(current_user), container: Container = Depends(get_container)) -> dr.DraftListOut:
    svc = container.mail.drafts
    return dr.DraftListOut(items=[await svc.view(user.id, x) for x in await svc.list_drafts(user.id, status)])


@router.get("/drafts/{draft_id}", response_model=dr.DraftOut)
async def get_draft(draft_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> dr.DraftOut:
    svc = container.mail.drafts
    return await svc.view(user.id, await svc.get(user.id, draft_id))


@router.patch("/drafts/{draft_id}", response_model=dr.DraftOut)
async def update_draft(draft_id: str, payload: dr.DraftPatchIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> dr.DraftOut:
    """Any change gives the draft a new version and content hash, so an earlier send confirmation no longer applies to it."""
    svc = container.mail.drafts
    return await svc.view(user.id, await svc.update(user.id, draft_id, payload))


@router.delete("/drafts/{draft_id}", status_code=204)
async def delete_draft(draft_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> Response:
    await container.mail.drafts.delete(user.id, draft_id)
    return Response(status_code=204)


@router.post("/drafts/{draft_id}/rewrite", response_model=dr.DraftOut, dependencies=PROVIDER)
async def rewrite_draft(draft_id: str, payload: dr.RewriteIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> dr.DraftOut:
    svc = container.mail.drafts
    return await svc.view(user.id, await svc.rewrite(user.id, draft_id, payload))


@router.post("/drafts/{draft_id}/subjects", response_model=dr.SubjectsOut, dependencies=PROVIDER)
async def suggest_subjects(draft_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> dr.SubjectsOut:
    return dr.SubjectsOut(subjects=await container.mail.drafts.subjects(user.id, draft_id))


@router.post("/drafts/{draft_id}/save-to-provider", response_model=dr.DraftOut, dependencies=PROVIDER)
async def save_draft_to_provider(draft_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> dr.DraftOut:
    """Also keeps a copy in your mailbox's own Drafts folder (needs permission to compose). It does not send anything."""
    svc = container.mail.drafts
    return await svc.view(user.id, await svc.save_to_provider(user.id, draft_id))


@router.get("/drafts/{draft_id}/preview", response_model=dr.PreviewOut)
async def preview_draft(draft_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> dr.PreviewOut:
    return await container.mail.drafts.preview(user.id, draft_id)


# ---------------------------------------------------------------- sending (Module 2 confirmation: there is no second confirmation system)
@router.post("/drafts/{draft_id}/send", response_model=sd.SendRequestOut, dependencies=PROVIDER)
async def request_send(draft_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> sd.SendRequestOut:
    """Starts the send as a Module 2 execution and stops at its confirmation. NOTHING IS SENT by this call. Show the preview, then confirm."""
    return await container.mail.sender.request(user.id, draft_id)


@router.post("/drafts/{draft_id}/confirm-send", response_model=sd.ConfirmSendOut, dependencies=PROVIDER)
async def confirm_send(draft_id: str, payload: sd.ConfirmSendIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> sd.ConfirmSendOut:
    """Confirms THIS draft's pending send (the plan hash binds it to the exact content), runs it, and reports the provider-verified outcome."""
    return await container.mail.sender.confirm(user.id, draft_id, payload.execution_id, payload.plan_hash)


@router.post("/drafts/{draft_id}/cancel", response_model=dr.DraftOut)
async def cancel_draft(draft_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> dr.DraftOut:
    doc = await container.mail.sender.cancel(user.id, draft_id)
    return await container.mail.drafts.view(user.id, doc)


@router.post("/drafts/{draft_id}/reconcile", response_model=sd.ReconcileOut, dependencies=PROVIDER)
async def reconcile_draft(draft_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> sd.ReconcileOut:
    """For a send whose outcome is unknown: look for the message in your Sent mail."""
    return await container.mail.sender.reconcile(user.id, draft_id)


@router.post("/drafts/{draft_id}/mark-unsent", response_model=dr.DraftOut)
async def mark_draft_unsent(draft_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> dr.DraftOut:
    """Your own decision that an unknown send did not happen. It re-opens the draft; sending again could create a duplicate if you are wrong."""
    doc = await container.mail.sender.mark_unsent(user.id, draft_id)
    return await container.mail.drafts.view(user.id, doc)


# ---------------------------------------------------------------- attachments
@router.get("/messages/{message_id}/attachments", response_model=ex.AttachmentListOut, dependencies=PROVIDER)
async def list_attachments(message_id: str, account_id: str | None = Query(None, max_length=40), user: User = Depends(current_user),
                           container: Container = Depends(get_container)) -> ex.AttachmentListOut:
    return await container.mail.attachments.list_received(user.id, message_id, account_id)


@router.get("/messages/{message_id}/attachments/{attachment_id}/text", response_model=ex.AttachmentTextOut, dependencies=PROVIDER)
async def attachment_text(message_id: str, attachment_id: str, account_id: str | None = Query(None, max_length=40), user: User = Depends(current_user),
                          container: Container = Depends(get_container)) -> ex.AttachmentTextOut:
    """Plain-text attachments only, within a size cap, shown as untrusted text."""
    return await container.mail.attachments.read_text(user.id, message_id, attachment_id, account_id)


@router.post("/messages/{message_id}/attachments/{attachment_id}/summarize", response_model=ex.AttachmentSummaryOut, dependencies=PROVIDER)
async def summarize_attachment(message_id: str, attachment_id: str, account_id: str | None = Query(None, max_length=40), user: User = Depends(current_user),
                               container: Container = Depends(get_container)) -> ex.AttachmentSummaryOut:
    return await container.mail.attachments.summarize(user.id, message_id, attachment_id, account_id)


@router.post("/drafts/{draft_id}/attachments", response_model=ex.AttachmentAddedOut, status_code=201, dependencies=PROVIDER)
async def add_draft_attachment(draft_id: str, file: UploadFile = File(...), user: User = Depends(current_user), container: Container = Depends(get_container)) -> ex.AttachmentAddedOut:
    """Attach a file YOU choose. Type and size are checked, the file is scanned when a scanner is configured, and it becomes part of what you confirm before sending."""
    limit = container.settings.email_attachment_max_bytes
    data = await file.read(limit + 1)  # never read more than one byte past the limit
    if len(data) > limit:
        raise ToolValidationError(f"That file is over {limit // (1024 * 1024)} MB.")
    if not file.filename:
        raise ToolValidationError("The file has no name.")
    doc, att = await container.mail.attachments.attach(user.id, draft_id, file.filename, data)
    return ex.AttachmentAddedOut(draft=await container.mail.drafts.view(user.id, doc), attachment=att)


@router.delete("/drafts/{draft_id}/attachments/{attachment_id}", response_model=dr.DraftOut)
async def remove_draft_attachment(draft_id: str, attachment_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> dr.DraftOut:
    return await container.mail.drafts.view(user.id, await container.mail.attachments.remove(user.id, draft_id, attachment_id))


# ---------------------------------------------------------------- follow-ups and insights
@router.get("/follow-ups", response_model=ex.FollowUpsOut, dependencies=PROVIDER)
async def follow_ups(days: int | None = Query(None, ge=1, le=60), account_id: str | None = Query(None, max_length=40), user: User = Depends(current_user),
                     container: Container = Depends(get_container)) -> ex.FollowUpsOut:
    return await container.mail.followups.overview(user.id, days=days or container.settings.email_followup_days, account_hint=account_id)


@router.post("/follow-ups/remind", response_model=ex.RemindOut, dependencies=PROVIDER)
async def follow_up_reminder(payload: ex.RemindIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> ex.RemindOut:
    """Creates ONE reminder per conversation, however many times you ask."""
    return await container.mail.followups.remind(user.id, payload.thread_id, payload.remind_at, payload.account_id)


@router.get("/insights", response_model=ex.InsightsOut, dependencies=PROVIDER)
async def insights(days: int = Query(30, ge=1, le=90), account_id: str | None = Query(None, max_length=40), user: User = Depends(current_user),
                   container: Container = Depends(get_container)) -> ex.InsightsOut:
    return await container.mail.insights.overview(user.id, days=days, account_hint=account_id)
