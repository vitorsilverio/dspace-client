"""Logging in through a browser window, for the methods where another site asks for the password."""

import asyncio
import threading
import time
from typing import Any
from urllib.parse import parse_qs
from urllib.parse import urlsplit

from dspace.exceptions import DSpaceAuthenticationError

# DSpace leaves the token here for a few seconds after the login, and scripts can't read it
COOKIE = "Authorization-cookie"
# Browsers that are already on the computer. The others are downloaded by Playwright
INSTALLED = ("chrome", "msedge")
# With these in a 401, a site asks for the password of its own, and the browser shows a window for it
BROWSER_LOGINS = ("basic", "digest", "negotiate", "ntlm")
REASONS = {
    "oidc.email-unverified": "the email address is not verified at the site that asked for the password",
    "orcid.generic-error": "DSpace needs an email address that is verified at ORCID and that ORCID may show it, and an "
    "account that can log in",
}


def token_in(headers: list[dict[str, str]]) -> str | None:
    """The login token among the headers of an answer, if it is there."""
    for header in headers:
        if header["name"].lower() == "set-cookie":
            # Some browsers join all the cookies of an answer in one header
            for cookie in header["value"].split("\n"):
                name, _, value = cookie.partition(";")[0].partition("=")
                if name.strip() == COOKIE and value.strip():
                    return value.strip()
    return None


def reason_of_refusal(address: str, status: int, headers: list[dict[str, str]]) -> str | None:
    """Why the server refused the login, or None when this answer doesn't refuse it.

    The people come back from the other site to an address such as ``api/authn/oidc``. DSpace answers there with the
    token. When it refuses them, it answers 401 or sends them to a page of the web interface, depending on the version
    and on the login. Other answers can come from something in front of the server, and the login can still go on.
    """
    back = urlsplit(address)
    if not back.path.rstrip("/").endswith(
        tuple(f"/api/authn/{name}" for name in ("shibboleth", "oidc", "orcid", "saml"))
    ):
        return None
    values = {header["name"].lower(): header["value"] for header in headers}
    target = urlsplit(values.get("location", ""))
    code = parse_qs(target.query).get("code", [""])[0]
    if 300 <= status < 400:
        if "/external-login/" in target.path:
            return "DSpace has no account for this user yet, and wants them to finish creating one in its web interface"
        if not (target.path.endswith("/error") and "status=401" in target.query):
            return None
    elif status != 401 or values.get("www-authenticate", "").lower().startswith(BROWSER_LOGINS):
        return None
    # What the other site said when it sent the people back without a login
    said = parse_qs(back.query)
    if error := " ".join(said.get("error", []) + said.get("error_description", [])):
        return f"the other site answered {error}"
    return REASONS.get(code, "it doesn't say why. The user may have no account there that can log in")


async def wait_for_token_in_thread(*args: Any) -> str:
    """The same as ``wait_for_token``, while other tasks go on. Cancelling it closes the window."""
    cancelled = threading.Event()
    try:
        return await asyncio.to_thread(wait_for_token, *args, cancelled)
    finally:
        # A thread can't be stopped from outside, and the program only ends after all of them
        cancelled.set()


def wait_for_token(
    location: str,
    servers: tuple[str, ...],
    browser: str,
    timeout: float,
    headless: bool,
    cancelled: threading.Event | None = None,
) -> str:
    """Open the login page in a new window, and wait until the user is back at the server."""
    try:
        from playwright.sync_api import Error
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise ImportError("Logging in with a browser needs: pip install dspace-client[browser]") from error

    with sync_playwright() as playwright:
        if browser in INSTALLED:
            window = playwright.chromium.launch(channel=browser, headless=headless)
        else:
            window = getattr(playwright, browser).launch(headless=headless)
        try:
            context = window.new_context()
            answers: list[Any] = []
            context.on("response", answers.append)
            page = context.new_page()
            deadline = time.monotonic() + timeout
            try:
                # The page goes on opening after this short time, and the loop below can be cancelled
                page.goto(location, timeout=min(timeout, 1) * 1000, wait_until="commit")
            except Error:
                # The address may not open, but the answers that came before it still count. When nothing opened, the
                # window shows the error and stays there for the user to try again or close
                pass
            while time.monotonic() < deadline:
                if cancelled and cancelled.is_set():
                    raise DSpaceAuthenticationError("The login was cancelled")
                while answers:
                    answer = answers.pop(0)
                    # Only the DSpace server can say who logged in
                    if answer.url.startswith(servers):
                        try:
                            headers = answer.headers_array()
                        except Error:
                            continue
                        if token := token_in(headers):
                            return token
                        if reason := reason_of_refusal(answer.url, answer.status, headers):
                            raise DSpaceAuthenticationError(f"The server refused the login: {reason}")
                if not context.pages:
                    raise DSpaceAuthenticationError("The browser window was closed before the login was finished")
                try:
                    context.pages[0].wait_for_timeout(200)
                except Error:
                    # The window was closed while waiting, which the next round finds out
                    pass
        finally:
            window.close()
    raise DSpaceAuthenticationError(f"The login was not finished in {timeout:g} seconds")
