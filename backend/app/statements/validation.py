"""Upload validation. Checks the file name, size and *actual content* (not just the declared type) before anything is stored.

Accepted today: plain-text CSV. Other formats are recognised by their signature and refused with a specific message, so a
renamed executable, archive or image can never be stored or parsed as a statement.
"""
import hashlib
import re
from dataclasses import dataclass

from app.core.errors import AppError

SUPPORTED_FORMATS = ("csv",)
_EXTENSIONS = {".csv": "csv"}
# Declared types that are plausible for a CSV (the browser/client chooses this value, so it is only a sanity check).
_OK_TYPES = {"text/csv", "text/plain", "application/csv", "application/vnd.ms-excel", "application/octet-stream", "text/x-csv", ""}
# Binary signatures must match the very start of the file exactly. (Executables also contain NUL bytes, which are caught below.)
_BINARY_SIGNATURES: list[tuple[bytes, str]] = [
    (b"%PDF", "PDF"), (b"PK\x03\x04", "Excel/ZIP"), (b"\xd0\xcf\x11\xe0", "legacy Excel/Office"), (b"\x89PNG", "image"),
    (b"\xff\xd8\xff", "image"), (b"GIF87a", "image"), (b"GIF89a", "image"), (b"\x1f\x8b", "compressed"), (b"\x7fELF", "executable"),
]
# Text signatures are matched case-insensitively after leading whitespace.
_TEXT_SIGNATURES: list[tuple[bytes, str]] = [(b"<!doctype html", "web page"), (b"<html", "web page"), (b"<?xml", "XML"),
                                              (b"{\\rtf", "document")]


class InvalidStatementFileError(AppError):
    status_code, code, message = 422, "invalid_statement_file", "That file can't be used as a statement."


class StatementTooLargeError(AppError):
    status_code, code, message = 413, "statement_too_large", "That file is too large."


@dataclass(frozen=True)
class ValidatedUpload:
    filename: str  # sanitized display name only: never used to build a path
    format: str
    size: int
    sha256: str
    text: str
    encoding: str


def sanitize_filename(name: str | None) -> str:
    base = (name or "statement").replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = re.sub(r"[^A-Za-z0-9._ -]", "_", base).strip(" .")
    return (cleaned or "statement")[:100]


def decode_text(data: bytes) -> tuple[str, str]:
    """(text, encoding). UTF-8 (with or without BOM) or Windows-1252, which many bank exports use."""
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise InvalidStatementFileError("The file's text encoding isn't supported. Export it as UTF-8 CSV.")


def validate_upload(filename: str | None, content_type: str | None, data: bytes, *, max_bytes: int) -> ValidatedUpload:
    name = sanitize_filename(filename)
    if not data:
        raise InvalidStatementFileError("The file is empty.")
    if len(data) > max_bytes:
        raise StatementTooLargeError(f"That file is larger than the {max_bytes // (1024 * 1024)} MB limit.")
    extension = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    fmt = _EXTENSIONS.get(extension)
    head = data[:32].lstrip().lower()
    for signature, label in [*[(s, lb) for s, lb in _BINARY_SIGNATURES if data.startswith(s)],
                             *[(s, lb) for s, lb in _TEXT_SIGNATURES if head.startswith(s)]]:
        raise InvalidStatementFileError(
            f"That looks like a {label} file. Only CSV statements are supported right now; export your transactions as CSV.")
    if fmt is None:
        raise InvalidStatementFileError("Only CSV statements (.csv) are supported right now.")
    declared = (content_type or "").split(";")[0].strip().lower()
    if declared not in _OK_TYPES:
        raise InvalidStatementFileError(f"The file type '{declared[:40]}' doesn't match a CSV statement.")
    if b"\x00" in data:
        raise InvalidStatementFileError("The file contains binary data and doesn't look like a text CSV.")
    text, encoding = decode_text(data)
    return ValidatedUpload(filename=name, format=fmt, size=len(data), sha256=hashlib.sha256(data).hexdigest(), text=text,
                           encoding=encoding)
