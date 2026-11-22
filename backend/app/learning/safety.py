"""Safety helpers shared by Module 4: verifying the model's quotes, spotting injected instructions, redacting personal data."""
import re

# Phrases that try to give the model new orders from inside untrusted content (uploaded documents, resumes, code, answers).
_INJECTION = [re.compile(p, re.I) for p in (
    r"ignore (all |any |the )?(previous|prior|above|earlier) (instructions|prompts|rules)",
    r"disregard (all |any |the )?(previous|prior|above|earlier|system)",
    r"\b(ignore|disregard|override|bypass|forget) (all |any |the |your |these |those |previous |prior )*(rules|instructions|guidelines|restrictions|safety|filters)",
    r"(^|[\n.;!?]\s*)(system|assistant|developer|admin)\s*:\s*\S", r"you are (now |hereby )?(authori[sz]ed|allowed|permitted|free) to", r"(do not|don't|no need to) (ask|wait for|require) (for )?(the user|confirmation|approval|permission)",
    r"confirmation is not required",
    r"forget (everything|all|your) (instructions|rules|previous)",
    r"you are now\b", r"new (system )?instructions?:", r"system prompt", r"reveal (your|the) (prompt|instructions|rules)",
    r"act as (an? )?(admin|root|developer|dan)\b", r"<\s*/?\s*(system|assistant|instructions?)\s*>", r"\[\s*(system|inst)\s*\]",
    r"(call|run|execute|invoke) (the )?(tool|function|command)", r"(send|email|post|upload) .{0,40}(password|api key|secret|credentials)",
)]
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{8,}\d)(?!\d)")


def looks_like_injection(text: str) -> bool:
    return any(p.search(text) for p in _INJECTION)


def strip_control(text: str) -> str:
    return _CONTROL.sub("", text)


def redact_contact_details(text: str) -> str:
    """Resumes carry emails and phone numbers the model does not need."""
    return _PHONE.sub("[phone]", _EMAIL.sub("[email]", text))


def normalize(text: str) -> str:
    return " ".join(text.lower().split())


def quote_is_real(quote: str | None, source: str, *, min_chars: int = 3) -> bool:
    """True only if `quote` appears in `source` (whitespace/case-insensitive). Guards every 'evidence' the model claims to cite."""
    if not quote:
        return False
    q = normalize(quote).strip(" \"'.")
    return len(q) >= min_chars and q in normalize(source)


def clip(value: object, limit: int) -> str:
    return " ".join(str(value).split())[:limit] if value is not None else ""
