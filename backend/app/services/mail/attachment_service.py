"""Attachments, both directions.

RECEIVED: list names/types/sizes (nothing opened); read or summarise only plain-text types, never anything risky, within a size cap, as untrusted text.
OUTGOING: only files the USER uploads to a draft. Type allowlist + signature check + executable refusal + optional malware scan (fail closed), a count and
total-size cap, stored privately, and part of the draft's content hash so a confirmation covers them. Nothing is ever attached or forwarded automatically.
"""
import hashlib
import uuid
from typing import Any

from bson import ObjectId
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.config import Settings
from app.core.errors import EmailStateError, RecordNotFoundError, ToolValidationError
from app.core.logging import audit
from app.core.tracing import private_trace
from app.learning.safety import looks_like_injection
from app.mail import safety
from app.mail.scanner import AttachmentScanner, ScannerUnavailableError, validate_attachment
from app.prompts.mail import ATTACHMENT_SYSTEM
from app.repositories.owned import OwnedRepository
from app.schemas import mail_extras as x
from app.schemas.mail_read import AttachmentOut
from app.services.learning.document_service import safe_filename
from app.services.mail.audit_log import MailAudit
from app.services.mail.draft_service import EDITABLE, DraftService, content_hash
from app.services.mail.search_service import SearchService, check_id
from app.storage import FileStoreError, LocalFileStore
from app.utils.time import utcnow

TEXT_LIMIT = 8000
SUMMARY_LIMIT = 20000


class AttachmentService:
    def __init__(self, settings: Settings, search: SearchService, drafts: DraftService, repo: OwnedRepository, files: LocalFileStore, scanner: AttachmentScanner,
                 audit_log: MailAudit, llm: Any) -> None:
        self._s = settings
        self._search = search
        self._drafts = drafts
        self._repo = repo
        self._files = files
        self._scanner = scanner
        self._audit = audit_log
        self._llm = llm

    # ------------------------------------------------------------------ received
    @staticmethod
    def _out(a) -> AttachmentOut:
        return AttachmentOut(id=a.id, message_id=a.message_id, filename=a.filename, content_type=a.content_type, size=a.size,
                             warning=safety.risky_attachment(a.filename, a.content_type), readable=safety.readable_attachment(a))

    async def list_received(self, user_id: ObjectId, message_id: str, account_hint: str | None = None) -> x.AttachmentListOut:
        _, atts = await self._search.list_attachments(user_id, message_id, account_hint)
        return x.AttachmentListOut(message_id=message_id, items=[self._out(a) for a in atts])

    async def _read(self, user_id: ObjectId, message_id: str, attachment_id: str, account_hint: str | None) -> tuple[Any, str]:
        check_id(message_id, "message")
        account, atts = await self._search.list_attachments(user_id, message_id, account_hint)
        att = next((a for a in atts if a.id == attachment_id), None)
        if att is None:
            raise RecordNotFoundError("That attachment was not found on this email.")  # also stops reading an id that belongs to some other message
        if (reason := safety.risky_attachment(att.filename, att.content_type)):
            raise ToolValidationError(f"I will not open this attachment: {reason}.")
        if not safety.readable_attachment(att):
            raise ToolValidationError("I can only read plain-text attachments (txt, md, csv, json and similar). PDF and Office files are not supported yet.")
        if att.size > self._s.email_attachment_read_max_bytes:
            raise ToolValidationError("That attachment is too large to read.")
        async with self._audit.track(user_id, "read_attachment", account, message_id=message_id, attachment_id=attachment_id):
            data = await self._search._provider().download_attachment(account, message_id, attachment_id, max_bytes=self._s.email_attachment_read_max_bytes)
        if b"\x00" in data:
            raise ToolValidationError("That file is not plain text, so it was not read.")
        return att, data.decode("utf-8", errors="replace")

    async def read_text(self, user_id: ObjectId, message_id: str, attachment_id: str, account_hint: str | None = None) -> x.AttachmentTextOut:
        att, raw = await self._read(user_id, message_id, attachment_id, account_hint)
        text = safety.prepare_for_model(raw, SUMMARY_LIMIT)
        return x.AttachmentTextOut(message_id=message_id, attachment_id=attachment_id, filename=att.filename, text=text[:TEXT_LIMIT], truncated=len(text) > TEXT_LIMIT or len(raw) > SUMMARY_LIMIT,
                                   injection_suspected=looks_like_injection(raw))

    async def summarize(self, user_id: ObjectId, message_id: str, attachment_id: str, account_hint: str | None = None) -> x.AttachmentSummaryOut:
        att, raw = await self._read(user_id, message_id, attachment_id, account_hint)
        text = safety.prepare_for_model(raw, SUMMARY_LIMIT)
        if not text.strip():
            raise ToolValidationError("That attachment has no readable text.")
        async with self._audit.track(user_id, "summarize_attachment", None, message_id=message_id, attachment_id=attachment_id):
            with private_trace():
                out = await self._llm.structured(x.AttachmentSummaryDraft, [SystemMessage(content=ATTACHMENT_SYSTEM),
                                                                            HumanMessage(content=f"<attachment name=\"{att.filename[:80]}\">\n{text}\n</attachment>")])
        return x.AttachmentSummaryOut(message_id=message_id, attachment_id=attachment_id, filename=att.filename, summary=out.summary, key_points=out.key_points[:8],
                                      injection_suspected=looks_like_injection(raw) or out.suspicious, truncated=len(raw) > SUMMARY_LIMIT)

    # ------------------------------------------------------------------ outgoing (user uploads only)
    async def attach(self, user_id: ObjectId, draft_ref: str, filename: str, data: bytes) -> tuple[dict[str, Any], x.DraftAttachmentOut]:
        doc = await self._drafts._doc(user_id, draft_ref)
        if doc["status"] not in EDITABLE:
            raise EmailStateError("This draft is being sent or was already sent, so attachments cannot be changed.")
        name = safe_filename(filename)
        existing = doc.get("attachments", [])
        if len(existing) >= self._s.email_max_attachments:
            raise ToolValidationError(f"A draft can have at most {self._s.email_max_attachments} attachments.")
        if len(data) + sum(a["size"] for a in existing) > self._s.email_attachment_max_bytes:
            raise ToolValidationError(f"Attachments can be at most {self._s.email_attachment_max_bytes // (1024 * 1024)} MB in total.")
        ctype = validate_attachment(name, data)
        digest = hashlib.sha256(data).hexdigest()
        if any(a["sha256"] == digest for a in existing):
            raise EmailStateError("That file is already attached to this draft.")
        try:
            scan = await self._scanner.scan(data, name)
        except ScannerUnavailableError as exc:  # a scanner is configured but cannot answer: refuse rather than attach something unchecked
            raise ToolValidationError("The file could not be scanned right now, so it was not attached. Try again shortly.") from exc
        if scan.status == "infected":
            audit("email_attachment_infected", user_id=str(user_id), engine=scan.engine)
            raise ToolValidationError("That file was flagged as malicious by the virus scanner, so it was not attached.")
        key = await self._files.save(str(user_id), data)
        att = {"id": uuid.uuid4().hex, "filename": name, "content_type": ctype, "size": len(data), "sha256": digest, "storage_key": key,
               "scan_status": scan.status, "scan_engine": scan.engine, "added_at": utcnow()}
        fields = {"attachments": [*existing, att], "version": doc["version"] + 1, "status": "GENERATED", "approved_hash": None, "provider_stale": bool(doc.get("provider_saved"))}
        fields["content_hash"] = content_hash({**doc, **fields})
        if not await self._repo.set(user_id, doc["_id"], fields, expect={"version": doc["version"], "status": doc["status"]}):
            await self._files.delete(key)
            raise EmailStateError("That draft changed at the same time. Reload it and try again.")
        audit("email_attachment_added", user_id=str(user_id), draft_id=str(doc["_id"]), scan=scan.status, size=len(data))
        return await self._drafts._doc(user_id, draft_ref), x.DraftAttachmentOut(id=att["id"], filename=name, content_type=ctype, size=len(data), scan_status=scan.status, scan_engine=scan.engine)

    async def remove(self, user_id: ObjectId, draft_ref: str, attachment_id: str) -> dict[str, Any]:
        doc = await self._drafts._doc(user_id, draft_ref)
        if doc["status"] not in EDITABLE:
            raise EmailStateError("This draft is being sent or was already sent, so attachments cannot be changed.")
        gone = next((a for a in doc.get("attachments", []) if a["id"] == attachment_id), None)
        if gone is None:
            raise RecordNotFoundError("That attachment is not on this draft.")
        kept = [a for a in doc["attachments"] if a["id"] != attachment_id]
        fields = {"attachments": kept, "version": doc["version"] + 1, "status": "GENERATED", "approved_hash": None, "provider_stale": bool(doc.get("provider_saved"))}
        fields["content_hash"] = content_hash({**doc, **fields})
        if not await self._repo.set(user_id, doc["_id"], fields, expect={"version": doc["version"], "status": doc["status"]}):
            raise EmailStateError("That draft changed at the same time. Reload it and try again.")
        try:
            await self._files.delete(gone["storage_key"])
        except FileStoreError:
            pass
        return await self._drafts._doc(user_id, draft_ref)
