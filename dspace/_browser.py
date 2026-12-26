"""Logging in through a browser window, for the methods where another site asks for the password."""

import time
from typing import Any

from dspace.exceptions import DSpaceAuthenticationError

# DSpace leaves the token here for a few seconds after the login, and scripts can't read it
COOKIE = "Authorization-cookie"
# Browsers that are already on the computer. The others are downloaded by Playwright
INSTALLED = ("chrome", "msedge")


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


def wait_for_token(location: str, servers: tuple[str, ...], browser: str, timeout: float, headless: bool) -> str:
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
                page.goto(location, timeout=timeout * 1000, wait_until="commit")
            except Error:
                # The address may not open, but the answers that came before it still count. When nothing opened, the
                # window shows the error and stays there for the user to try again or close
                pass
            while time.monotonic() < deadline:
                while answers:
                    answer = answers.pop(0)
                    # Only the DSpace server can say who logged in
                    if answer.url.startswith(servers):
                        try:
                            token = token_in(answer.headers_array())
                        except Error:
                            continue
                        if token:
                            return token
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
