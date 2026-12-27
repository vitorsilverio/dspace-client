"""Users, groups, permissions and the login through a browser. test_server.py checks the same on a real DSpace."""

import asyncio
import json
import threading
import time

import pytest
from conftest import DSO

from dspace import AsyncDSpaceClient
from dspace import DSpaceApiError
from dspace import DSpaceAuthenticationError
from dspace import DSpaceClient
from dspace import DSpaceItem
from dspace import DSpaceObject
from dspace import PolicyAction
from dspace import Registration
from dspace import _browser
from dspace.dspace_client import DSpaceClient as OrdinaryClient

API = "/server/api"
PERSON = {**DSO, "canLogIn": True, "email": "someone@example.org", "requireCertificate": False, "type": "eperson"}
OIDC = 'password realm="DSpace REST API", oidc realm="DSpace REST API", location="https://idp.example.org/login"'


def page(name, *objects):
    return {
        "_embedded": {name: list(objects)},
        "_links": {},
        "page": {"size": 20, "totalElements": len(objects), "totalPages": 1, "number": 0},
    }


def test_nobody_is_logged_in(client):
    assert client.get_authentication_status().authenticated is False
    assert client.get_current_user() is None


def test_acting_as_another_user_ends_with_the_block(server, logged_in):
    with pytest.raises(DSpaceApiError), logged_in.acting_as("someone") as client:
        client.get_group("missing")
    assert server.last["headers"]["X-On-Behalf-Of"] == "someone"
    logged_in.get_items()
    assert "X-On-Behalf-Of" not in server.last["headers"]


def test_acting_as_does_not_change_other_threads(server):
    with OrdinaryClient(server.url) as client, client.acting_as("someone"):
        thread = threading.Thread(target=client.get_items)
        thread.start()
        thread.join()
        assert "X-On-Behalf-Of" not in server.last["headers"]
        with client.acting_as("another"):
            client.get_items()
            assert server.last["headers"]["X-On-Behalf-Of"] == "another"
        client.get_items()
        assert server.last["headers"]["X-On-Behalf-Of"] == "someone"


def test_new_user(server, logged_in):
    server.replies["POST", f"{API}/eperson/epersons"] = PERSON
    logged_in.create_eperson("someone@example.org", "Jane", "Doe", metadata={"eperson.phone": "1"})
    assert json.loads(server.last["body"]) == {
        "email": "someone@example.org",
        "canLogIn": True,
        "requireCertificate": False,
        "metadata": {
            "eperson.phone": [{"value": "1"}],
            "eperson.firstname": [{"value": "Jane"}],
            "eperson.lastname": [{"value": "Doe"}],
        },
        "type": "eperson",
    }


def test_forgotten_password(server, client):
    server.replies |= {("POST", f"{API}/eperson/registrations"): None, ("PATCH", f"{API}/eperson/epersons/u"): PERSON}
    client.request_password_reset("someone@example.org", captcha="solved")
    assert server.last["query"] == {"accountRequestType": ["forgot"]}
    assert server.last["headers"]["x-captcha-payload"] == "solved"
    client.change_password("u", "new", token="abc")
    assert server.last["query"] == {"token": ["abc"]}
    assert json.loads(server.last["body"]) == [{"op": "add", "path": "/password", "value": {"new_password": "new"}}]


def test_registration(server, client):
    server.replies |= {
        ("GET", f"{API}/eperson/registrations/search/findByToken"): {"id": 1, "email": None, "type": "registration"},
        ("PATCH", f"{API}/eperson/registrations/1"): None,
        ("POST", f"{API}/eperson/epersons"): PERSON,
        ("POST", f"{API}/eperson/epersons/u"): PERSON,
    }
    registration = client.find_registration("abc")
    client.update_registration_email(registration, "abc", "a@example.org")
    assert json.loads(server.last["body"]) == [{"op": "add", "path": "/email", "value": ["a@example.org"]}]
    client.update_registration_email(Registration(id=1, email="old@example.org"), "abc", "a@example.org")
    assert json.loads(server.last["body"])[0]["op"] == "replace"

    found = ("GET", f"{API}/eperson/registrations/search/findByToken")
    server.replies[found] = {"id": 1, "email": "a@example.org", "type": "registration"}
    client.create_eperson_from_registration("def", "Jane", "Doe", "secret")
    assert server.last["query"] == {"token": ["def"]}
    body = json.loads(server.last["body"])
    # Without the email here, the server creates an account that nobody can log in to
    assert (body["email"], body["password"]) == ("a@example.org", "secret")
    client.merge_registration("u", "def", ["eperson.firstname", "eperson.lastname"])
    assert server.last["query"] == {"token": ["def"], "override": ["eperson.firstname,eperson.lastname"]}


def test_a_policy_is_for_a_user_or_a_group(logged_in):
    with pytest.raises(ValueError):
        logged_in.create_resource_policy("i", PolicyAction.READ)
    with pytest.raises(ValueError):
        logged_in.create_resource_policy("i", PolicyAction.READ, eperson="u", group="g")


def test_authorizations(server, logged_in):
    server.replies["GET", f"{API}/authz/authorizations/search/object"] = page("authorizations", {"id": "a"})
    server.replies["GET", f"{API}/authz/authorizations/search/objects"] = page("authorizations")
    item = DSpaceItem(id="i", type="item", inArchive=True, discoverable=True, withdrawn=False)
    assert logged_in.get_authorizations(item, feature="withdrawItem").objects[0].id == "a"
    assert server.last["query"]["uri"] == [f"{server.url}api/core/items/i"]
    logged_in.get_authorizations_of_objects([item, item], features=["a", "b"])
    assert server.last["query"] == {
        "uuid": ["i", "i"],
        "type": ["core.items"],
        "feature": ["a", "b"],
        "size": ["20"],
    }
    with pytest.raises(ValueError):
        logged_in.get_authorizations(DSpaceObject(id="x", type="metadataschema"))
    with pytest.raises(ValueError):
        logged_in.get_authorizations_of_objects([item, DSpaceObject(id="c", type="collection")])


class FakeAnswer:
    def __init__(self, url, *cookies, status=200, **headers):
        self.url = url
        self.status = status
        self.headers = [("set-cookie", cookie) for cookie in cookies]
        self.headers += [(name.replace("_", "-"), value) for name, value in headers.items()]

    def headers_array(self):
        return [{"name": name, "value": value} for name, value in self.headers]


class FakeBrowser:
    """Stands in for Playwright. The CI also logs in with a real browser, in test_browser.py."""

    def __init__(self, answers, closed_by_user=False):
        self.answers = answers
        self.pages = [] if closed_by_user else [self]
        self.opened = None
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def __call__(self):
        return self

    @property
    def chromium(self):
        return self

    def launch(self, channel, headless):
        return self

    def new_context(self):
        return self

    def on(self, event, callback):
        self.callback = callback

    def new_page(self):
        return self

    def goto(self, address, **kwargs):
        self.opened = address
        for answer in self.answers:
            self.callback(answer)

    def wait_for_timeout(self, milliseconds):
        pass

    def close(self):
        self.closed = True


@pytest.fixture
def use_browser(monkeypatch):
    sync_api = pytest.importorskip("playwright.sync_api")

    def use(*args, **kwargs):
        browser = FakeBrowser(*args, **kwargs)
        monkeypatch.setattr(sync_api, "sync_playwright", browser)
        return browser

    return use


def test_login_with_browser(server, client, use_browser):
    server.login_methods = OIDC
    token = server.new_token()
    browser = use_browser(
        [
            # Another site can't choose who is logged in
            FakeAnswer("https://idp.example.org/login", "Authorization-cookie=wrong"),
            FakeAnswer(f"{server.url}api", "DSPACE-XSRF-COOKIE=x", "Authorization-cookie=; Max-Age=0"),
            FakeAnswer(f"{server.url}api/authn/oidc?code=1", f"Authorization-cookie={token}; Path=/server; HttpOnly"),
        ]
    )
    client.login_with_browser()
    assert browser.opened == "https://idp.example.org/login"
    assert browser.closed
    login = [r for r in server.requests if r["path"] == f"{API}/authn/login"][-1]
    assert login["headers"]["Authorization"] == f"Bearer {token}"
    client.get_items()
    assert "Authorization" in server.last["headers"]


UI = "https://ui.example.org"


@pytest.mark.parametrize(
    "path, answer, reason",
    [
        # DSpace 8 and later, and ORCID in every version
        (
            "api/authn/oidc?error=access_denied&error_description=Not+allowed",
            {"status": 302, "location": f"{UI}/error?status=401&code=oidc.generic-error"},
            "the other site answered access_denied Not allowed",
        ),
        (
            "api/authn/oidc?code=1",
            {"status": 302, "location": f"{UI}/error?status=401&code=oidc.email-unverified"},
            "the email address is not verified",
        ),
        (
            "api/authn/oidc?code=1",
            {"status": 302, "location": f"{UI}/error?status=401&code=oidc.generic-error"},
            "may have no account there",
        ),
        (
            "api/authn/orcid?code=1",
            {"status": 302, "location": f"{UI}/error?status=401&code=orcid.generic-error"},
            "verified at ORCID",
        ),
        (
            "api/authn/orcid?code=1",
            {"status": 302, "location": f"{UI}/external-login/abc"},
            "no account for this user yet",
        ),
        # OIDC in DSpace 7, and Shibboleth and SAML in every version
        (
            "api/authn/shibboleth",
            {"status": 401, "www_authenticate": 'password realm="DSpace REST API", shibboleth realm="DSpace REST API"'},
            "may have no account there",
        ),
    ],
)
def test_login_with_browser_that_the_server_refuses(server, client, use_browser, path, answer, reason):
    server.login_methods = OIDC
    browser = use_browser([FakeAnswer(server.url + path, **answer)])
    with pytest.raises(DSpaceAuthenticationError, match=f"The server refused the login: .*{reason}"):
        client.login_with_browser()
    assert browser.closed


def test_login_with_browser_goes_on_after_other_answers(server, client, use_browser):
    server.login_methods = OIDC
    token = server.new_token()
    back = f"{server.url}api/authn/shibboleth"
    use_browser(
        [
            FakeAnswer(f"{server.url}api/authn/status", status=401),
            FakeAnswer(back, status=302, location="https://idp.example.org/login?status=401"),
            FakeAnswer(back, status=401, www_authenticate="Negotiate"),
            FakeAnswer(back, status=503),
            # The token comes with an error when the page to go to afterwards is not one that the server allows
            FakeAnswer(back, f"Authorization-cookie={token}; Path=/server; HttpOnly", status=400),
        ]
    )
    client.login_with_browser()
    login = [r for r in server.requests if r["path"] == f"{API}/authn/login"][-1]
    assert login["headers"]["Authorization"] == f"Bearer {token}"


def test_login_with_browser_that_is_not_finished(server, client, use_browser):
    server.login_methods = OIDC
    browser = use_browser([], closed_by_user=True)
    with pytest.raises(DSpaceAuthenticationError, match="closed"):
        client.login_with_browser("oidc")
    assert browser.closed
    use_browser([])
    with pytest.raises(DSpaceAuthenticationError, match="0.01 seconds"):
        client.login_with_browser("oidc", timeout=0.01)


def test_cancelled_async_login_does_not_hold_the_program(server, use_browser):
    server.login_methods = OIDC
    browser = use_browser([])

    async def cancel():
        async with AsyncDSpaceClient(server.url) as client:
            login = asyncio.create_task(client.login_with_browser(timeout=10))
            while browser.opened is None:
                await asyncio.sleep(0.01)
            login.cancel()
            with pytest.raises(asyncio.CancelledError):
                await login

    start = time.monotonic()
    # It only returns when no thread is left
    asyncio.run(cancel())
    assert time.monotonic() - start < 5
    assert browser.closed


def test_login_with_browser_needs_a_method_that_the_server_has(server):
    client = DSpaceClient(server.url)
    with pytest.raises(ValueError, match="it has none"):
        client.login_with_browser()
    server.login_methods = OIDC + ', orcid realm="DSpace REST API", location="https://orcid.org/oauth"'
    with pytest.raises(ValueError, match="oidc, orcid"):
        client.login_with_browser()


@pytest.mark.parametrize("separator", ["\n", None])
def test_finds_the_token_among_joined_cookies(separator):
    cookies = ["a=1; Path=/", "Authorization-cookie=abc; HttpOnly"]
    values = [separator.join(cookies)] if separator else cookies
    assert _browser.token_in([{"name": "set-cookie", "value": value} for value in values]) == "abc"
