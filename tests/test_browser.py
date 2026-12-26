"""Logs in to a real, disposable DSpace with a real browser. Run with ``pytest -m browser`` (see the README)."""

import os

import pytest

from dspace import DSpaceClient

pytestmark = pytest.mark.browser


def test_login_with_oidc():
    with DSpaceClient(os.environ.get("DSPACE_URL", "http://localhost:8080/server/")) as client:
        assert "oidc" in [method.name for method in client.get_login_methods()]
        browser = os.environ.get("TEST_BROWSER", "chrome")
        client.login_with_browser("oidc", browser=browser, headless=True, timeout=60)
        user = client.get_current_user()
        assert user.email == "browser@example.org"
        assert client.get_authentication_status().authenticationMethod == "oidc"
        assert client.is_authorized("administratorOf") is False
