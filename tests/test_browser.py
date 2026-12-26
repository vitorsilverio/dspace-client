"""Logs in to a real, disposable DSpace with a real browser. Run with ``pytest -m browser`` (see the README)."""

import asyncio
import os
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer

import pytest

from dspace import DSpaceClient
from dspace import _browser

BROWSER = os.environ.get("TEST_BROWSER", "chrome")

pytestmark = pytest.mark.browser


def test_login_with_oidc():
    with DSpaceClient(os.environ.get("DSPACE_URL", "http://localhost:8080/server/")) as client:
        assert "oidc" in [method.name for method in client.get_login_methods()]
        client.login_with_browser("oidc", browser=BROWSER, headless=True, timeout=60)
        user = client.get_current_user()
        assert user.email == "browser@example.org"
        assert client.get_authentication_status().authenticationMethod == "oidc"
        assert client.is_authorized("administratorOf") is False


@contextmanager
def slow_server(seconds: float):
    """A server that takes this long to say who logged in."""
    stop = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if not stop.wait(seconds):
                self.send_response(200)
                self.send_header("Set-Cookie", "Authorization-cookie=token; Path=/; HttpOnly")
                self.end_headers()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/"
    finally:
        stop.set()
        server.shutdown()
        server.server_close()


def test_waits_for_a_slow_page():
    with slow_server(4) as address:
        assert _browser.wait_for_token(address, (address,), BROWSER, 30, True) == "token"


def test_cancelling_the_async_login_closes_the_window():
    async def cancel():
        login = asyncio.create_task(_browser.wait_for_token_in_thread(address, (address,), BROWSER, 60, True))
        await asyncio.sleep(3)
        login.cancel()
        with pytest.raises(asyncio.CancelledError):
            await login

    with slow_server(60) as address:
        start = time.monotonic()
        # It only returns when no thread is left
        asyncio.run(cancel())
        assert time.monotonic() - start < 20
