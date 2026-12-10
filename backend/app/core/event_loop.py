"""Quiet a known Windows asyncio false alarm.

On Windows, Python's Proactor event loop logs "Exception in callback _ProactorBasePipeTransport._call_connection_lost()" with
ConnectionAbortedError [WinError 10053] / ConnectionResetError [WinError 10054] whenever the OTHER side drops a connection first: a browser tab
closing, a streaming chat reply being cancelled, the dev proxy restarting, or the server shutting down while clients are connected. The connection
is already gone and nothing is lost; the traceback is only noise (CPython issues 83413 / 91227). This handler swallows exactly that case and passes
every other loop error to the default handler, so real problems are still logged.
"""
import asyncio
import sys
from typing import Any

_HARMLESS = (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)


def _is_harmless(context: dict[str, Any]) -> bool:
    exc = context.get("exception")
    if not isinstance(exc, _HARMLESS):
        return False
    where = f"{context.get('message', '')} {context.get('handle', '')} {context.get('transport', '')}"
    return "_call_connection_lost" in where or "Proactor" in where or getattr(exc, "winerror", None) in (10053, 10054)


def quiet_disconnect_errors(loop: asyncio.AbstractEventLoop | None = None) -> None:
    """Install the filter on the running loop (Windows only; other platforms don't produce this noise)."""
    if sys.platform != "win32":
        return
    loop = loop or asyncio.get_running_loop()
    previous = loop.get_exception_handler()

    def handler(lp: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
        if _is_harmless(context):
            return
        if previous is not None:
            previous(lp, context)
        else:
            lp.default_exception_handler(context)

    loop.set_exception_handler(handler)
