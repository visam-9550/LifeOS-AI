"""Pure-ASGI middleware (safe with streaming/SSE responses, unlike BaseHTTPMiddleware)."""
import json
import re
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_body
from app.utils.request_context import set_request_id


class RequestContextMiddleware:
    """Assigns a request id (echoed in `X-Request-ID`) and adds baseline security headers."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_id = uuid.uuid4().hex
        set_request_id(request_id)

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = message.setdefault("headers", [])
                headers.extend([(b"x-request-id", request_id.encode()), (b"x-content-type-options", b"nosniff"),
                                (b"x-frame-options", b"DENY"), (b"referrer-policy", b"no-referrer"),
                                (b"cache-control", b"no-store")])
            await send(message)

        await self.app(scope, receive, send_wrapper)


class RequestSizeLimitMiddleware:
    """Rejects bodies above `max_bytes` — by Content-Length up front and by counting streamed bytes.
    `overrides` raises the limit for specific exact paths (e.g. file upload) without relaxing it anywhere else."""

    def __init__(self, app: ASGIApp, max_bytes: int, overrides: dict[str, int] | None = None, pattern_overrides: dict[str, int] | None = None) -> None:
        self.app = app
        self.max_bytes = max_bytes
        self.overrides = overrides or {}
        # Paths that contain an id (e.g. /drafts/<id>/attachments): matched with a FULL regex match, so only that exact route shape gets the larger limit.
        self.pattern_overrides = [(re.compile(p), limit) for p, limit in (pattern_overrides or {}).items()]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        limit = self.overrides.get(path) or next((lim for rx, lim in self.pattern_overrides if rx.fullmatch(path)), self.max_bytes)
        declared = dict(scope["headers"]).get(b"content-length")
        if declared and declared.isdigit() and int(declared) > limit:
            return await self._reject(send)

        received = 0
        too_large = False

        async def limited_receive() -> Message:
            nonlocal received, too_large
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    too_large = True
                    return {"type": "http.request", "body": b"", "more_body": False}
            return message

        rejected = False

        async def guarded_send(message: Message) -> None:
            # If the streamed body blew the limit, whatever the app answers (likely a 422 for the
            # truncated body) is replaced by a single 413 and further app output is dropped.
            nonlocal rejected
            if rejected:
                return
            if too_large:
                rejected = True
                return await self._reject(send)
            await send(message)

        await self.app(scope, limited_receive, guarded_send)

    async def _reject(self, send: Send) -> None:
        body = json.dumps(error_body("payload_too_large", "Request body is too large.")).encode()
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
