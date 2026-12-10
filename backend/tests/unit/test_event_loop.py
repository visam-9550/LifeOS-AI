"""The Windows disconnect-noise filter swallows only the harmless WinError 10053/10054 callbacks and passes everything else on."""
import asyncio
import sys

import pytest

from app.core.event_loop import _is_harmless, quiet_disconnect_errors


def aborted() -> ConnectionAbortedError:
    e = ConnectionAbortedError(10053, "An established connection was aborted by the software in your host machine")
    e.winerror = 10053
    return e


def test_only_the_disconnect_callback_is_considered_harmless():
    assert _is_harmless({"message": "Exception in callback _ProactorBasePipeTransport._call_connection_lost()", "exception": aborted()})
    reset = ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")
    reset.winerror = 10054
    assert _is_harmless({"message": "socket.send() raised exception.", "exception": reset})
    assert not _is_harmless({"message": "Exception in callback _ProactorBasePipeTransport._call_connection_lost()", "exception": ValueError("real bug")})
    assert not _is_harmless({"message": "Task exception was never retrieved", "exception": RuntimeError("boom")})


@pytest.mark.skipif(sys.platform != "win32", reason="the filter is only installed on Windows")
async def test_the_installed_handler_drops_noise_and_forwards_real_errors():
    loop = asyncio.get_running_loop()
    seen: list[dict] = []
    loop.set_exception_handler(lambda lp, ctx: seen.append(ctx))
    quiet_disconnect_errors(loop)
    handler = loop.get_exception_handler()
    handler(loop, {"message": "Exception in callback _ProactorBasePipeTransport._call_connection_lost()", "exception": aborted()})
    handler(loop, {"message": "Task exception was never retrieved", "exception": RuntimeError("boom")})
    assert [c["message"] for c in seen] == ["Task exception was never retrieved"]
    loop.set_exception_handler(None)
