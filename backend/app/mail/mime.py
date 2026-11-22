"""Safe MIME composition for outgoing mail.

Header injection is the classic email attack: a CR/LF inside a subject or address would let text add headers (Bcc, ...). Every header
value is checked and rejected here, so nothing from a user or a model can reach the wire unchecked. Bodies are plain text.
"""
import base64
import mimetypes
import re
import uuid
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formataddr

from email_validator import EmailNotValidError, validate_email

from app.core.errors import ToolValidationError
from app.mail.providers.base import DraftPayload, EmailAddress

_CTRL = re.compile(r"[\r\n\x00]")
_CONTENT_TYPE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]*/[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]*$")
MESSAGE_ID_DOMAIN = "lifeos.mail"


def new_message_id() -> str:
    return f"<{uuid.uuid4().hex}@{MESSAGE_ID_DOMAIN}>"


def check_header(value: str, field: str) -> str:
    if _CTRL.search(value):
        raise ToolValidationError(f"The {field} cannot contain line breaks.")
    return value.strip()


def parse_address(value: str, *, field: str = "recipient") -> EmailAddress:
    """Validate ONE address (syntax only, no DNS lookups). `Name <a@b.com>` is accepted; the name is kept clean."""
    text = check_header(value, field)
    name = None
    if "<" in text and text.endswith(">"):
        name, _, rest = text.rpartition("<")
        text, name = rest[:-1], (" ".join(name.split()).strip('" ') or None)
    try:
        result = validate_email(text.strip(), check_deliverability=False)
    except EmailNotValidError as exc:
        raise ToolValidationError(f"'{value[:80]}' is not a valid email address.") from exc
    return EmailAddress(email=result.normalized.lower(), name=name[:80] if name else None)


def _addr(a: EmailAddress) -> str:
    return formataddr((a.name, a.email)) if a.name else a.email


def build_raw(payload: DraftPayload, *, sender: str) -> tuple[str, str]:
    """(base64url RFC 2822 message, its Message-ID). Raises ToolValidationError on anything unsafe."""
    if not payload.to:
        raise ToolValidationError("An email needs at least one recipient.")
    msg = EmailMessage(policy=SMTP)
    message_id = payload.client_message_id or new_message_id()
    msg["From"] = sender
    msg["To"] = ", ".join(_addr(a) for a in payload.to)
    if payload.cc:
        msg["Cc"] = ", ".join(_addr(a) for a in payload.cc)
    if payload.bcc:
        msg["Bcc"] = ", ".join(_addr(a) for a in payload.bcc)
    msg["Subject"] = check_header(payload.subject, "subject")
    msg["Message-ID"] = check_header(message_id, "message id")
    if payload.in_reply_to:
        msg["In-Reply-To"] = check_header(payload.in_reply_to, "reply reference")
    if payload.references:
        msg["References"] = check_header(payload.references, "references")
    msg.set_content(payload.body.replace("\r\n", "\n"), charset="utf-8")
    for att in payload.attachments:
        ctype = att.content_type if _CONTENT_TYPE.match(att.content_type or "") else (mimetypes.guess_type(att.filename)[0] or "application/octet-stream")
        main, _, sub = ctype.partition("/")
        msg.add_attachment(att.data, maintype=main, subtype=sub, filename=check_header(att.filename, "attachment name"))
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    return raw, message_id
