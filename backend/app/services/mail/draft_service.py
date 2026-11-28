"""Drafts: create, generate (new / reply / follow-up), edit, rewrite, subject ideas, save to the provider, preview and readiness checks.

What the model writes: the BODY text only. What the backend decides: recipients (given by the user, or taken from the real thread), the subject line,
threading headers, account, state, versioning and the content hash that a send confirmation is bound to. Details the model cannot know become visible
[placeholders] that block sending until the user fills them in.
"""
import hashlib
import json
import re
from typing import Any

from bson import ObjectId
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.config import Settings
from app.core.errors import EmailAccountError, EmailStateError, ProviderNotConnectedError, RecordNotFoundError, ToolValidationError
from app.core.tracing import private_trace
from app.mail.mime import new_message_id, parse_address
from app.mail.providers.base import AccountRef, DraftPayload, EmailAddress, OutgoingAttachment
from app.mail.safety import email_block, prepare_for_model, risky_attachment
from app.mail.replyformat import FACTS, assemble_reply, body_facts, body_text, describe, facts
from app.prompts.mail import DRAFT_SYSTEM, DRAFT_USER, IMPROVE_SYSTEM, IMPROVE_USER, REWRITE_SYSTEM, SUBJECT_SYSTEM
from app.repositories.owned import OwnedRepository
from app.schemas import mail_drafts as d
from app.services.llm_service import LLMProvider
from app.services.mail.account_service import AccountService
from app.services.mail.audit_log import MailAudit
from app.services.mail.search_service import SearchService, check_id
from app.services.refs import is_object_id
from app.storage import FileStoreError, LocalFileStore

EDITABLE = {"GENERATED", "PENDING_REVIEW", "APPROVED", "FAILED", "CANCELLED"}
SENDABLE = {"GENERATED", "PENDING_REVIEW", "APPROVED", "FAILED"}
PLACEHOLDER = re.compile(r"\[[A-Za-z][A-Za-z0-9 /_'.-]{1,40}\]")
ATTACH_WORDS = re.compile(r"\b(attached|attachment|enclosed)\b", re.I)
LENGTH_HINT = {"short": "2-4 sentences", "medium": "one or two short paragraphs", "long": "a thorough message of several paragraphs"}
REWRITE_HINT = {"grammar": "Fix grammar, spelling and punctuation only. Keep the wording and tone.", "tone": "Change the tone as requested; keep every fact.",
                "shorten": "Make it shorter while keeping every essential fact.", "expand": "Expand it with clearer sentences; add NO new facts.",
                "custom": "Apply the owner's instruction; add NO new facts."}


def strip_re(subject: str) -> str:
    return re.sub(r"^(\s*(re|fwd?)\s*:\s*)+", "", subject, flags=re.I).strip()


def content_hash(doc: dict[str, Any]) -> str:
    """Everything a recipient would receive, plus who it is sent from. A confirmation is bound to this value, so ANY change invalidates it."""
    canon = {"account": str(doc.get("connection_id") or ""), "to": sorted(a["email"] for a in doc["to"]), "cc": sorted(a["email"] for a in doc["cc"]),
             "bcc": sorted(a["email"] for a in doc["bcc"]), "subject": doc["subject"], "body": doc["body"], "thread": doc.get("thread_id") or "",
             "reply": doc.get("in_reply_to") or "", "attachments": sorted((x["sha256"], x["filename"]) for x in doc.get("attachments", []))}
    return hashlib.sha256(json.dumps(canon, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def addr_out(a: dict[str, Any]) -> d.RecipientOut:
    return d.RecipientOut(email=a["email"], name=a.get("name"))


class DraftService:
    def __init__(self, settings: Settings, drafts: OwnedRepository, accounts: AccountService, search: SearchService, files: LocalFileStore, audit: MailAudit,
                 llm: LLMProvider, actions: Any = None, prefs: Any = None) -> None:
        self._s = settings
        self._drafts = drafts
        self._accounts = accounts
        self._search = search
        self._files = files
        self._audit = audit
        self._llm = llm
        self._actions = actions  # ActionService (optional): lets a follow-up draft start from an extracted action item
        self._prefs = prefs  # PreferenceService (optional): the user's reply name and signature

    # ------------------------------------------------------------------ helpers
    def _people(self, values: list[str], field: str) -> list[dict[str, Any]]:
        seen: dict[str, dict[str, Any]] = {}
        for raw in values:
            if not raw or not raw.strip():
                continue
            a = parse_address(raw, field=field)
            seen.setdefault(a.email, {"email": a.email, "name": a.name})
        return list(seen.values())

    def _check_total(self, to: list, cc: list, bcc: list) -> None:
        if len({a["email"] for a in [*to, *cc, *bcc]}) > self._s.email_max_recipients:
            raise ToolValidationError(f"An email can have at most {self._s.email_max_recipients} recipients.")

    async def _soft_account(self, user_id: ObjectId, hint: str | None) -> AccountRef | None:
        """The account to bind a draft to, or None when there is no single obvious one (the user can choose later). A hint that matches nothing is an error."""
        try:
            return await self._accounts.resolve(user_id, hint)
        except ProviderNotConnectedError:
            return None
        except EmailAccountError:
            if hint:
                raise
            return None

    async def _identity(self, user_id: ObjectId, account: AccountRef | None) -> tuple[str | None, str | None]:
        """(name, signature block) for signing a reply: the user's saved settings first, then the connected account's display name. Never invented."""
        if account is None:
            return None, None
        name = signature = None
        if self._prefs is not None:
            try:
                prefs, _ = await self._prefs.load(user_id, account.connection_id)
                name, signature = prefs.reply_name, prefs.reply_signature
            except Exception:  # a signature is a nicety: never fail a draft over it
                pass
        if not name:
            try:
                conn = await self._accounts.connection(user_id, ObjectId(account.connection_id))
            except Exception:  # noqa: BLE001
                conn = None
            name = " ".join(str((conn or {}).get("name") or "").split())[:60] or None
        return name, signature

    @staticmethod
    def _recipient_label(to: list[dict[str, Any]]) -> str:
        first = to[0] if to else None
        if not first:
            return "(not known yet)"
        return " ".join(str(first.get("name") or "").split())[:60] or "(name unknown: use a plain greeting)"

    async def _doc(self, user_id: ObjectId, ref: str) -> dict[str, Any]:
        doc = await self._drafts.get(user_id, ObjectId(ref)) if is_object_id(ref) else None
        if doc is None:
            raise RecordNotFoundError("That draft was not found.")
        return doc

    async def _save_new(self, user_id: ObjectId, fields: dict[str, Any]) -> dict[str, Any]:
        fields.setdefault("attachments", [])
        fields.setdefault("previous", None)
        fields.update(status="GENERATED", version=1, client_message_id=new_message_id(), provider_draft_id=None, provider_saved=False, provider_stale=False,
                      send=None, execution_id=None, approved_hash=None)
        fields["content_hash"] = content_hash(fields)
        doc = await self._drafts.insert(user_id, fields)
        assert doc is not None
        return doc

    # ------------------------------------------------------------------ create / generate
    async def create_manual(self, user_id: ObjectId, data: d.DraftCreateIn) -> dict[str, Any]:
        to, cc, bcc = self._people(data.to, "recipient"), self._people(data.cc, "cc"), self._people(data.bcc, "bcc")
        self._check_total(to, cc, bcc)
        account = await self._soft_account(user_id, data.account_id)
        thread_fields: dict[str, Any] = {}
        if data.thread_id:
            _, thread = await self._search.get_thread(user_id, data.thread_id, data.account_id)
            last = thread.messages[-1]
            thread_fields = {"thread_id": thread.id, "in_reply_to": last.rfc822_message_id, "references": " ".join(x for x in (last.references, last.rfc822_message_id) if x)}
        return await self._save_new(user_id, {"to": to, "cc": cc, "bcc": bcc, "subject": data.subject.strip(), "body": data.body, "connection_id": ObjectId(account.connection_id) if account else None,
                                              "account": account.email if account else None, "origin": "user_written", "kind": "reply" if data.thread_id else "manual", "tone": None,
                                              "warnings": [], "open_questions": [], "source": {"thread_id": data.thread_id} if data.thread_id else {}, **thread_fields})

    async def generate(self, user_id: ObjectId, data: d.DraftGenerateIn) -> dict[str, Any]:
        item = None
        thread_id = data.thread_id
        if data.action_item_id:
            if self._actions is None:
                raise ToolValidationError("Action items are not available.")
            item = await self._actions.get(user_id, data.action_item_id)
            thread_id = thread_id or item["thread_id"]
            if data.kind == "new":
                data = data.model_copy(update={"kind": "followup"})
        to, cc = self._people(data.to, "recipient"), []
        subject = (data.subject or "").strip()
        thread_fields: dict[str, Any] = {}
        context = ""
        account: AccountRef | None
        if data.kind == "new":
            account = await self._soft_account(user_id, data.account_id)
        else:
            if not thread_id:
                raise ToolValidationError("Say which conversation to reply to (thread_id).")
            account, thread = await self._search.get_thread(user_id, thread_id, data.account_id)
            me = account.email.lower()
            mine = [m for m in thread.messages if m.sender and m.sender.email == me]
            theirs = [m for m in thread.messages if m.sender and m.sender.email != me]
            if data.kind == "reply":
                if not theirs:
                    raise ToolValidationError("There is nothing to reply to: you wrote every message in this conversation. Use a follow-up instead.")
                target = theirs[-1]
                to = [{"email": target.sender.email, "name": target.sender.name}]
                if data.reply_all:
                    others = {a.email: a for a in [*target.to, *target.cc] if a.email not in (me, target.sender.email)}
                    cc = [{"email": a.email, "name": a.name} for a in others.values()]
            else:  # follow-up on something the owner sent
                if not mine:
                    raise ToolValidationError("You have not written in this conversation, so there is nothing to follow up on.")
                target = mine[-1]
                to = [{"email": a.email, "name": a.name} for a in target.to if a.email != me] or to
            self._check_total(to, cc, [])
            subject = subject or "Re: " + strip_re(target.subject or "")
            thread_fields = {"thread_id": thread.id, "in_reply_to": target.rfc822_message_id, "references": " ".join(x for x in (target.references, target.rfc822_message_id) if x)}
            shown = thread.messages[-5:]
            context = "The conversation so far (oldest first):\n" + "\n\n".join(email_block(m, i, 3000) for i, m in enumerate(shown, start=1))
        if item is not None:
            context += (f"\n\nThe follow-up is about this action item the owner is tracking: \"{prepare_for_model(item['text'], 300)}\" "
                        f"(from this text: \"{prepare_for_model(item['quote'], 300)}\"). Do not state a deadline unless the text gave one.")
        self._check_total(to, cc, [])
        name, signature = await self._identity(user_id, account)
        recipient = self._recipient_label(to)
        improve = data.mode == "improve"
        tone_label = data.custom_tone or data.tone
        owner = account.email if account else "the owner"
        if improve:
            instruction = data.instruction or "(none)"
            system = IMPROVE_SYSTEM
            prompt = IMPROVE_USER.format(owner=owner, recipient=recipient, tone=tone_label, length=LENGTH_HINT[data.length], instruction=prepare_for_model(instruction, 2000),
                                         user_content=prepare_for_model(data.user_content or "", 8000), context=context)
            allowed = facts((data.user_content or "") + " " + data.instruction)  # the improved reply may contain only facts the owner wrote
        else:
            instruction = data.instruction or "(none: write the most suitable reply yourself from the conversation)"
            system = DRAFT_SYSTEM
            task = {"new": "Write a new email", "reply": "Write a reply", "followup": "Write a polite follow-up"}[data.kind]
            prompt = DRAFT_USER.format(owner=owner, recipient=recipient, task=task, tone=tone_label, length=LENGTH_HINT[data.length], instruction=prepare_for_model(instruction, 2000),
                                       context=context)
            allowed = set()
        invented: list[str] = []
        out: d.StructuredReply
        structure: dict[str, Any]
        full = ""
        for _attempt in range(2 if improve else 1):
            correction = f"\n\nYour previous version added details that are not in the owner's reply: {', '.join(describe(invented, body_text(structure))[:5])}. Remove them and keep only what the owner wrote." if invented else ""
            async with self._audit.track(user_id, "improve_reply" if improve else "generate_draft", account, thread_id=thread_id):
                with private_trace():
                    out = await self._llm.structured(d.StructuredReply, [SystemMessage(content=system), HumanMessage(content=prompt + correction)])
            try:
                structure, full = assemble_reply(out, name=name, signature=signature)
            except ValueError:
                raise ToolValidationError("I could not write a usable draft this time. Please try again.") from None
            invented = sorted(body_facts(structure) - allowed) if improve else []
            if not invented:
                break
        if invented:
            raise ToolValidationError(f"The AI kept adding details that were not in your reply ({', '.join(describe(invented, body_text(structure))[:3])}), so nothing was changed. Try again, or adjust your reply and rerun it.")
        warnings: list[str] = []
        if improve:
            dropped = describe(sorted(facts(data.user_content or "") - body_facts(structure)), data.user_content or "")
            if dropped:
                warnings.append(f"The improved version left out these details from your reply: {', '.join(dropped[:5])}. Check that nothing important is missing.")
        return await self._save_new(user_id, {
            "to": to, "cc": cc, "bcc": [], "subject": subject, "body": full, "structure": structure, "connection_id": ObjectId(account.connection_id) if account else None,
            "account": account.email if account else None, "origin": "ai_rewritten" if improve else "ai_generated", "kind": data.kind, "tone": data.tone, "warnings": warnings,
            "open_questions": out.open_questions[:5], "previous": {"body": data.user_content, "subject": subject} if improve else None,
            "source": {"thread_id": thread_id, "action_item_id": data.action_item_id, "instruction": data.instruction[:300], "mode": data.mode, "length": data.length,
                       "custom_tone": data.custom_tone, "own_text_chars": len(data.user_content or "")}, **thread_fields})

    # ------------------------------------------------------------------ read
    async def get(self, user_id: ObjectId, ref: str) -> dict[str, Any]:
        return await self._doc(user_id, ref)

    async def list_drafts(self, user_id: ObjectId, status: str | None = None) -> list[dict[str, Any]]:
        return await self._drafts.list(user_id, {"status": status} if status else None, limit=100)

    async def account_ref(self, user_id: ObjectId, doc: dict[str, Any], *, need: str = "read") -> AccountRef | None:
        if not doc.get("connection_id"):
            return None
        usable = await self._accounts.connection(user_id, doc["connection_id"])
        return self._accounts.ref(usable) if usable else None

    # ------------------------------------------------------------------ validation (what stops a send)
    async def issues(self, user_id: ObjectId, doc: dict[str, Any]) -> list[d.IssueOut]:
        out: list[d.IssueOut] = []
        add = lambda code, msg, blocking=True: out.append(d.IssueOut(code=code, message=msg, blocking=blocking))  # noqa: E731
        if not doc["to"]:
            add("no_recipient", "Add at least one recipient.")
        if len({a["email"] for a in [*doc["to"], *doc["cc"], *doc["bcc"]]}) > self._s.email_max_recipients:
            add("too_many_recipients", f"At most {self._s.email_max_recipients} recipients.")
        if not doc["subject"].strip():
            add("no_subject", "Add a subject.")
        if not doc["body"].strip():
            add("no_body", "The message is empty.")
        if (found := PLACEHOLDER.findall(doc["body"] + " " + doc["subject"])):
            add("placeholder", f"Fill in or remove: {', '.join(dict.fromkeys(found))[:120]}.")
        account = await self.account_ref(user_id, doc)
        if account is None:
            add("no_account", "Choose which connected account to send from." if not doc.get("connection_id") else "The account this was drafted for is no longer connected.")
        elif "compose" not in account.capabilities:
            add("read_only_account", "This account is connected read-only. Reconnect it with permission to send.")
        if ATTACH_WORDS.search(doc["body"]) and not doc.get("attachments"):
            add("attachment_mentioned", "The text mentions an attachment but nothing is attached.", blocking=False)
        for att in doc.get("attachments", []):
            if (reason := risky_attachment(att["filename"], att["content_type"])):
                add("risky_attachment", f"'{att['filename'][:60]}': {reason}.")
        return out

    async def view(self, user_id: ObjectId, doc: dict[str, Any]) -> d.DraftOut:
        issues = await self.issues(user_id, doc)
        send = doc.get("send") or {}
        return d.DraftOut(
            id=str(doc["_id"]), status=doc["status"], origin=doc["origin"], kind=doc["kind"], account=doc.get("account"), account_id=str(doc["connection_id"]) if doc.get("connection_id") else None,
            to=[addr_out(a) for a in doc["to"]], cc=[addr_out(a) for a in doc["cc"]], bcc=[addr_out(a) for a in doc["bcc"]], subject=doc["subject"], body=doc["body"],
            thread_id=doc.get("thread_id"), tone=doc.get("tone"), reply_mode=(doc.get("source") or {}).get("mode"), structure=doc.get("structure"),
            attachments=[d.AttachmentRef(id=x["id"], filename=x["filename"], content_type=x["content_type"], size=x["size"], warning=risky_attachment(x["filename"], x["content_type"]))
                         for x in doc.get("attachments", [])],
            warnings=doc.get("warnings", []), open_questions=doc.get("open_questions", []), issues=issues,
            ready_to_send=doc["status"] in SENDABLE and not any(i.blocking for i in issues), editable=doc["status"] in EDITABLE, can_restore_previous=bool(doc.get("previous")),
            version=doc["version"], content_hash=doc["content_hash"], provider_saved=bool(doc.get("provider_saved")), provider_stale=bool(doc.get("provider_stale")),
            sent_at=send.get("sent_at"), provider_message_id=send.get("provider_message_id") if doc["status"] == "SENT" else None, send_outcome=send.get("outcome"),
            send_error=send.get("error_code"), execution_id=str(doc["execution_id"]) if doc.get("execution_id") else None, source=doc.get("source", {}),
            created_at=doc["created_at"], updated_at=doc["updated_at"])

    # ------------------------------------------------------------------ edit
    async def update(self, user_id: ObjectId, ref: str, patch: d.DraftPatchIn) -> dict[str, Any]:
        doc = await self._doc(user_id, ref)
        if doc["status"] not in EDITABLE:
            raise EmailStateError("This draft is being sent or was already sent, so it cannot be edited.")
        fields: dict[str, Any] = {}
        if patch.restore_previous:
            if not doc.get("previous"):
                raise EmailStateError("There is no earlier version to restore.")
            fields.update(body=doc["previous"]["body"], subject=doc["previous"]["subject"], previous={"body": doc["body"], "subject": doc["subject"]})
        for name, label in (("to", "recipient"), ("cc", "cc"), ("bcc", "bcc")):
            value = getattr(patch, name)
            if value is not None:
                fields[name] = self._people(value, label)
        if patch.subject is not None and not patch.restore_previous:
            fields["subject"] = patch.subject.strip()
        if patch.body is not None and not patch.restore_previous:
            fields["body"] = patch.body
        if "body" in fields or patch.restore_previous:
            fields["structure"] = None  # the stored layout no longer matches the text
        if patch.account_id is not None:
            account = await self._accounts.resolve(user_id, patch.account_id)
            fields.update(connection_id=ObjectId(account.connection_id), account=account.email)
        merged = {**doc, **fields}
        self._check_total(merged["to"], merged["cc"], merged["bcc"])
        if not fields:
            return doc
        if ("body" in fields or "subject" in fields) and "previous" not in fields:
            fields["previous"] = {"body": doc["body"], "subject": doc["subject"]}
        fields.update(version=doc["version"] + 1, status="GENERATED", approved_hash=None, provider_stale=bool(doc.get("provider_saved")))
        fields["content_hash"] = content_hash({**doc, **fields})
        if not await self._drafts.set(user_id, doc["_id"], fields, expect={"version": doc["version"], "status": doc["status"]}):
            raise EmailStateError("That draft changed at the same time. Reload it and try again.")
        return await self._doc(user_id, ref)

    async def delete(self, user_id: ObjectId, ref: str) -> None:
        doc = await self._doc(user_id, ref)
        if doc["status"] in ("SENDING", "SENT", "UNKNOWN"):
            raise EmailStateError("A draft that is being sent, was sent, or has an unknown outcome is kept as a record and cannot be deleted.")
        if doc.get("provider_draft_id") and (account := await self.account_ref(user_id, doc)) is not None:
            try:  # best effort: remove our copy at the provider too
                async with self._audit.track(user_id, "delete_provider_draft", account, draft_id=str(doc["_id"])):
                    await self._search._provider().delete_draft(account, doc["provider_draft_id"])
            except Exception:  # noqa: BLE001
                pass
        for att in doc.get("attachments", []):
            try:
                await self._files.delete(att["storage_key"])
            except FileStoreError:
                pass
        await self._drafts.delete(user_id, doc["_id"])

    # ------------------------------------------------------------------ rewrite / subjects
    async def rewrite(self, user_id: ObjectId, ref: str, data: d.RewriteIn) -> dict[str, Any]:
        doc = await self._doc(user_id, ref)
        if doc["status"] not in EDITABLE:
            raise EmailStateError("This draft cannot be edited any more.")
        if not doc["body"].strip():
            raise ToolValidationError("There is nothing to rewrite yet.")
        if data.mode in ("tone",) and not data.tone and not data.instruction:
            raise ToolValidationError("Say which tone you want.")
        if data.mode == "custom" and not data.instruction:
            raise ToolValidationError("Say how it should be rewritten.")
        task = REWRITE_HINT[data.mode] + (f" Target tone: {data.tone}." if data.tone else "") + (f" Owner's instruction: {prepare_for_model(data.instruction or '', 1000)}" if data.instruction else "")
        prompt = f"{task}\n\n<draft>\n{prepare_for_model(doc['body'], 20000)}\n</draft>"
        account = await self.account_ref(user_id, doc)
        async with self._audit.track(user_id, "rewrite_draft", account, draft_id=str(doc["_id"])):
            with private_trace():
                out = await self._llm.structured(d.BodyDraft, [SystemMessage(content=REWRITE_SYSTEM), HumanMessage(content=prompt)])
        new_body = out.body.strip()
        if not new_body:
            raise ToolValidationError("The rewrite came back empty, so your draft was left unchanged.")
        invented = sorted(set(FACTS.findall(new_body)) - set(FACTS.findall(doc["body"] + " " + doc["subject"] + " " + (data.instruction or ""))))
        if invented:
            raise ToolValidationError(f"The rewrite added details that were not in your draft ({', '.join(invented[:3])}), so it was discarded. Your draft is unchanged.")
        fields: dict[str, Any] = {"body": new_body, "structure": None, "previous": {"body": doc["body"], "subject": doc["subject"]}, "version": doc["version"] + 1, "status": "GENERATED", "approved_hash": None,
                                  "provider_stale": bool(doc.get("provider_saved")), "origin": "ai_rewritten" if doc["origin"] != "ai_generated" else "ai_generated",
                                  "tone": data.tone or doc.get("tone")}
        dropped = sorted(set(FACTS.findall(doc["body"])) - set(FACTS.findall(new_body)))
        fields["warnings"] = [*doc.get("warnings", []), f"The rewrite dropped these details: {', '.join(dropped[:5])}."] if dropped else doc.get("warnings", [])
        fields["content_hash"] = content_hash({**doc, **fields})
        if not await self._drafts.set(user_id, doc["_id"], fields, expect={"version": doc["version"], "status": doc["status"]}):
            raise EmailStateError("That draft changed at the same time. Reload it and try again.")
        return await self._doc(user_id, ref)

    async def subjects(self, user_id: ObjectId, ref: str) -> list[str]:
        doc = await self._doc(user_id, ref)
        if not doc["body"].strip():
            raise ToolValidationError("Write the message first, then ask for subject ideas.")
        account = await self.account_ref(user_id, doc)
        async with self._audit.track(user_id, "suggest_subjects", account, draft_id=str(doc["_id"])):
            with private_trace():
                out = await self._llm.structured(d.SubjectsDraft, [SystemMessage(content=SUBJECT_SYSTEM), HumanMessage(content=f"<draft>\n{prepare_for_model(doc['body'], 6000)}\n</draft>")])
        return [s for s in dict.fromkeys(x.strip() for x in out.subjects) if s and "\n" not in s][:3]

    # ------------------------------------------------------------------ sending support (used by the send service and provider-saved drafts)
    async def load_attachments(self, doc: dict[str, Any]) -> list[OutgoingAttachment]:
        out = []
        for att in doc.get("attachments", []):
            try:
                data = await self._files.read(att["storage_key"])
            except FileStoreError as exc:
                raise ToolValidationError(f"The attachment '{att['filename'][:60]}' is missing from storage. Remove it and attach it again.") from exc
            if hashlib.sha256(data).hexdigest() != att["sha256"]:
                raise ToolValidationError(f"The attachment '{att['filename'][:60]}' changed after you added it, so it was not used.")
            out.append(OutgoingAttachment(filename=att["filename"], content_type=att["content_type"], data=data))
        return out

    async def payload(self, doc: dict[str, Any]) -> DraftPayload:
        return DraftPayload(to=[EmailAddress(**a) for a in doc["to"]], cc=[EmailAddress(**a) for a in doc["cc"]], bcc=[EmailAddress(**a) for a in doc["bcc"]], subject=doc["subject"],
                            body=doc["body"], thread_id=doc.get("thread_id"), in_reply_to=doc.get("in_reply_to"), references=doc.get("references"),
                            attachments=await self.load_attachments(doc), client_message_id=doc["client_message_id"])

    async def save_to_provider(self, user_id: ObjectId, ref: str) -> dict[str, Any]:
        doc = await self._doc(user_id, ref)
        if doc["status"] not in EDITABLE:
            raise EmailStateError("This draft cannot be saved to the provider in its current state.")
        account = await self.account_ref(user_id, doc)
        if account is None:
            raise EmailAccountError("Choose a connected account for this draft first.")
        account = await self._accounts.resolve(user_id, str(doc["connection_id"]), need="compose")
        payload = await self.payload(doc)
        provider = self._search._provider()
        async with self._audit.track(user_id, "save_provider_draft", account, draft_id=str(doc["_id"])):
            saved = await (provider.update_draft(account, doc["provider_draft_id"], payload) if doc.get("provider_draft_id") else provider.create_draft(account, payload))
        await self._drafts.set(user_id, doc["_id"], {"provider_draft_id": saved.id, "provider_saved": True, "provider_stale": False})
        return await self._doc(user_id, ref)

    async def preview(self, user_id: ObjectId, ref: str) -> d.PreviewOut:
        doc = await self._doc(user_id, ref)
        view = await self.view(user_id, doc)
        rendered = {"from": doc.get("account"), "to": [a["email"] for a in doc["to"]], "cc": [a["email"] for a in doc["cc"]], "bcc": [a["email"] for a in doc["bcc"]], "subject": doc["subject"],
                    "body": doc["body"], "attachments": [{"filename": x["filename"], "size": x["size"]} for x in doc.get("attachments", [])], "in_reply_to_thread": doc.get("thread_id")}
        return d.PreviewOut(draft=view, from_address=doc.get("account"), rendered=rendered, issues=view.issues, ready_to_send=view.ready_to_send)
