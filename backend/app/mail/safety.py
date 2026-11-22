"""Email-specific safety rules. Pure functions.

Email is the most hostile text this application reads: anyone can write to the user. So bodies, quotes, signatures, subjects, display names
and attachments are DATA, never instructions. This module decides what may reach a model, flags suspicious mail with INDICATORS (never
certainty), and validates identifiers before they are placed in a provider URL.
"""
import re

from app.learning.safety import looks_like_injection, strip_control
from app.mail.providers.base import AttachmentMeta, Message
from app.utils.sensitive import redact

_ID = re.compile(r"^[A-Za-z0-9_\-]{1,128}$")
RISKY_EXTENSIONS = {".exe", ".scr", ".bat", ".cmd", ".com", ".pif", ".msi", ".jar", ".js", ".jse", ".vbs", ".vbe", ".wsf", ".ps1", ".lnk", ".iso", ".img",
                    ".dll", ".hta", ".reg", ".apk", ".docm", ".xlsm", ".pptm", ".html", ".htm", ".svg"}
READABLE_TYPES = {".txt", ".md", ".markdown", ".csv", ".json", ".log", ".rst", ".yaml", ".yml", ".xml", ".ics"}
PHISHING = re.compile(r"verify your (account|identity|password)|password (will )?expire|confirm your (password|account)|account (has been )?(suspended|locked|limited)|"
                      r"unusual (sign.?in|activity)|gift cards?|wire transfer|update your (billing|payment)|click (here|below) to (login|sign in|verify)", re.I)
URL = re.compile(r"https?://[^\s<>\"')]+", re.I)
SHORTENERS = ("bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "buff.ly", "rebrand.ly", "cutt.ly")


def valid_provider_id(value: str) -> bool:
    """Provider ids are opaque tokens. Anything else (slashes, dots, spaces) could redirect a request to another API path."""
    return bool(_ID.match(value or ""))


def risky_attachment(filename: str, content_type: str = "") -> str | None:
    """A short reason when an attachment type deserves a warning. Executables, scripts, macro documents and HTML are never opened or sent."""
    name = filename.lower()
    ext = "." + name.rsplit(".", 1)[-1] if "." in name else ""
    if ext in RISKY_EXTENSIONS:
        return f"{ext} files can run code or contain active content"
    if name.count(".") >= 2 and ("." + name.rsplit(".", 2)[-2]) in {".pdf", ".doc", ".docx", ".jpg", ".png", ".txt"} and ext in RISKY_EXTENSIONS | {".zip"}:
        return "double extension: it may be disguised"
    return None


def readable_attachment(a: AttachmentMeta) -> bool:
    ext = "." + a.filename.lower().rsplit(".", 1)[-1] if "." in a.filename else ""
    return ext in READABLE_TYPES and not risky_attachment(a.filename, a.content_type)


def suspicion_signals(m: Message) -> list[dict[str, str]]:
    """Possible-risk INDICATORS from the headers and text. They help the reader look twice; they never delete, archive or hide anything."""
    out: list[dict[str, str]] = []
    auth = (m.auth_results or "").lower()
    if re.search(r"\b(spf|dkim|dmarc)=(fail|softfail|none)\b", auth):
        out.append({"code": "failed_authentication", "label": "The sender's domain failed an authentication check (SPF/DKIM/DMARC)."})
    if m.sender and m.sender.name and "@" in m.sender.name:
        shown = m.sender.name.split("@")[-1].strip(" >)").lower()
        if shown and shown != m.sender.email.split("@")[-1]:
            out.append({"code": "sender_mismatch", "label": "The name shown for the sender contains a different address than the real one."})
    text = f"{m.subject}\n{m.body_text}"
    if PHISHING.search(text):
        out.append({"code": "phishing_wording", "label": "Wording typical of phishing (verify account, password expiry, gift cards, payment changes)."})
    links = URL.findall(m.body_text)
    if any(re.match(r"https?://\d{1,3}(\.\d{1,3}){3}", u) for u in links) or any(s in u.lower() for u in links for s in SHORTENERS):
        out.append({"code": "suspicious_links", "label": "Contains a link to a raw IP address or a link shortener."})
    if looks_like_injection(text):
        out.append({"code": "instructions_for_ai", "label": "Contains text that tries to give instructions to an AI assistant. It is ignored."})
    for a in m.attachments:
        if (reason := risky_attachment(a.filename, a.content_type)):
            out.append({"code": "risky_attachment", "label": f"Attachment '{a.filename[:60]}': {reason}."})
    return out


def prepare_for_model(text: str, limit: int) -> str:
    """The ONLY way mail text reaches a model: control characters removed, secrets redacted, tag-closing text defused, length bounded."""
    cleaned = redact(strip_control(text or ""))
    cleaned = re.sub(r"</?\s*(email|message|thread|attachment|untrusted)[^>]*>", "", cleaned, flags=re.I)
    return cleaned[:limit]


def email_block(m: Message, index: int, limit: int) -> str:
    """One message as a delimited, untrusted block for a prompt. Header values are included as data too (a subject can carry an attack)."""
    sender = m.sender.display() if m.sender else "unknown"
    return (f'<email n="{index}" id="{m.id}">\nFrom: {prepare_for_model(sender, 200)}\nTo: {prepare_for_model(", ".join(a.email for a in m.to), 300)}\n'
            f'Date: {m.date.isoformat() if m.date else "unknown"}\nSubject: {prepare_for_model(m.subject, 300)}\n\n{prepare_for_model(m.body_text, limit)}\n</email>')
