"""Assembles an AI-written reply from its parts and checks that it is shaped like a proper email.

The model supplies a greeting, paragraphs, a closing sentence and a sign-off PHRASE. This code adds the owner's name or saved signature (the model never writes the name),
removes duplicated greetings, closings and stray subject lines, and produces one `full_email` plus the structure the UI renders.
"""
import re
from typing import Any

from app.schemas.mail_drafts import StructuredReply

FACTS = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+|https?://\S+|\d[\d,.:/-]*\d|\d")  # addresses, links and numbers: what must never be invented
DEFAULT_GREETING = "Hello,"
DEFAULT_SIGN_OFF = "Best regards"


def _norm(text: str) -> str:
    return " ".join(text.split()).strip().lower().rstrip(",.!: ")


def _paragraphs(raw: list[str]) -> list[str]:
    out: list[str] = []
    for chunk in raw:
        for block in re.split(r"\n\s*\n", chunk.replace("\r", "").strip()):
            lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in block.split("\n")]
            lines = [ln for ln in lines if ln and not re.match(r"(?i)^subject\s*:", ln)]
            if lines:
                out.append("\n".join(lines))
    return out


def assemble_reply(parts: StructuredReply, *, name: str | None, signature: str | None) -> tuple[dict[str, Any], str]:
    """(structure, full_email). Raises ValueError when the model returned no usable text."""
    greeting = " ".join(parts.greeting.split()).rstrip(",.!: ")
    greeting = f"{greeting}," if greeting else DEFAULT_GREETING
    sign_phrase = " ".join(parts.sign_off.split()).rstrip(",.!: ") or DEFAULT_SIGN_OFF
    paragraphs = _paragraphs(parts.paragraphs)
    # a model sometimes repeats the greeting or the sign-off inside the body
    if paragraphs and _norm(paragraphs[0].split("\n")[0]) == _norm(greeting):
        rest = "\n".join(paragraphs[0].split("\n")[1:]).strip()
        paragraphs = ([rest] if rest else []) + paragraphs[1:]
    while len(paragraphs) > 1 and _norm(paragraphs[-1]) in (_norm(sign_phrase), _norm(DEFAULT_SIGN_OFF), "thanks", "thank you", "regards", "kind regards", "sincerely"):
        paragraphs.pop()
    if not paragraphs:
        raise ValueError("empty reply")
    closing = " ".join(parts.closing.split())
    if closing and _norm(paragraphs[-1]) == _norm(closing):
        closing = ""
    block = signature.strip() if signature and signature.strip() else f"{sign_phrase},\n{name}" if name else f"{sign_phrase},"
    body_text = "\n\n".join([greeting, *paragraphs, *([closing] if closing else [])])
    full = f"{body_text}\n\n{block}"
    return {"greeting": greeting, "body": paragraphs, "closing": closing or None, "signature": block}, full


def facts(text: str) -> set[str]:
    """Addresses, links and numbers in a text, without trailing punctuation ("boss@x.com." is "boss@x.com")."""
    return {t.rstrip(".,;:!?)") for t in FACTS.findall(text)} - {""}


def body_text(structure: dict[str, Any]) -> str:
    """The part the model wrote (the signature is excluded: it comes from the owner's settings)."""
    return "\n".join([structure["greeting"], *structure["body"], structure.get("closing") or ""])


def body_facts(structure: dict[str, Any]) -> set[str]:
    return facts(body_text(structure))


def describe(tokens: list[str], text: str) -> list[str]:
    """Each fact as the whole word it sits in ("5pm" rather than "5"), so a person can see what is meant."""
    out: list[str] = []
    for t in tokens:
        word = next((w.strip(".,;:!?()\"'") for w in text.split() if t in w), t)
        out.append(word or t)
    return list(dict.fromkeys(out))
