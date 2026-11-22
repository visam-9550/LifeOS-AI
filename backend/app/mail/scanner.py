"""Attachment scanning and validation.

`validate_attachment` is always on: an allowlist of file types, the file's own signature must match its extension (a renamed program is refused), and
anything that starts like a Windows or Linux executable is refused whatever it is called. Malware scanning is a plug-in: with `EMAIL_CLAMAV_HOST` set,
every upload is streamed to a ClamAV daemon and an infected OR unscannable file is refused (fail closed). Without it, files are reported as "not scanned".
"""
import asyncio
import struct
from dataclasses import dataclass
from typing import Literal, Protocol

from app.core.config import Settings
from app.core.errors import ToolValidationError

PK = b"PK\x03\x04"
# extension -> (content type, required leading bytes or None for text that must decode as UTF-8)
ALLOWED: dict[str, tuple[str, bytes | None]] = {
    ".pdf": ("application/pdf", b"%PDF"), ".png": ("image/png", b"\x89PNG\r\n\x1a\n"), ".jpg": ("image/jpeg", b"\xff\xd8\xff"), ".jpeg": ("image/jpeg", b"\xff\xd8\xff"),
    ".gif": ("image/gif", b"GIF8"), ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", PK),
    ".xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", PK), ".pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", PK),
    ".txt": ("text/plain", None), ".md": ("text/markdown", None), ".csv": ("text/csv", None), ".json": ("application/json", None), ".ics": ("text/calendar", None), ".log": ("text/plain", None)}
EXECUTABLE_MAGIC = (b"MZ", b"\x7fELF", b"\xca\xfe\xba\xbe", b"\xfe\xed\xfa", b"#!")


def validate_attachment(filename: str, data: bytes) -> str:
    """The content type to use (derived from the extension, never taken from the client), or a ToolValidationError."""
    name = filename.lower()
    ext = "." + name.rsplit(".", 1)[-1] if "." in name else ""
    if ext not in ALLOWED:
        raise ToolValidationError(f"'{filename[:60]}' is not an allowed attachment type. Allowed: " + ", ".join(sorted(ALLOWED)) + ".")
    if not data:
        raise ToolValidationError("That file is empty.")
    if any(data.startswith(m) for m in EXECUTABLE_MAGIC):
        raise ToolValidationError("That file looks like a program or script, whatever its name says, so it cannot be attached.")
    ctype, signature = ALLOWED[ext]
    if signature is not None:
        if not data.startswith(signature):
            raise ToolValidationError(f"'{filename[:60]}' does not look like a real {ext} file.")
    else:
        if b"\x00" in data:
            raise ToolValidationError(f"'{filename[:60]}' is not a plain text file.")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ToolValidationError(f"'{filename[:60]}' is not valid UTF-8 text.") from exc
    return ctype


@dataclass(frozen=True)
class ScanResult:
    status: Literal["clean", "infected", "not_scanned"]
    engine: str
    detail: str | None = None


class AttachmentScanner(Protocol):
    async def scan(self, data: bytes, filename: str) -> ScanResult: ...


class ScannerUnavailableError(Exception):
    pass


class NullScanner:
    async def scan(self, data: bytes, filename: str) -> ScanResult:
        return ScanResult("not_scanned", "none", "No malware scanner is configured.")


class ClamAVScanner:
    """Streams the file to clamd with the INSTREAM command (length-prefixed chunks, zero-length terminator)."""

    def __init__(self, host: str, port: int, timeout: float = 20.0) -> None:
        self._host, self._port, self._timeout = host, port, timeout

    async def scan(self, data: bytes, filename: str) -> ScanResult:
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(self._host, self._port), self._timeout)
            try:
                writer.write(b"zINSTREAM\0")
                for i in range(0, len(data), 8192):
                    chunk = data[i:i + 8192]
                    writer.write(struct.pack("!I", len(chunk)) + chunk)
                writer.write(struct.pack("!I", 0))
                await writer.drain()
                reply = (await asyncio.wait_for(reader.read(1024), self._timeout)).decode(errors="replace").strip("\0\n ")
            finally:
                writer.close()
        except (OSError, asyncio.TimeoutError) as exc:
            raise ScannerUnavailableError() from exc
        if reply.endswith("OK"):
            return ScanResult("clean", "clamav")
        if reply.endswith("FOUND"):
            return ScanResult("infected", "clamav", reply.split(":", 1)[-1].replace("FOUND", "").strip()[:80])
        raise ScannerUnavailableError()


def build_scanner(settings: Settings) -> AttachmentScanner:
    return ClamAVScanner(settings.email_clamav_host, settings.email_clamav_port) if settings.email_clamav_host else NullScanner()
