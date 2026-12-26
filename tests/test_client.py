import json
import logging
import time

import httpx
import pytest

from dspace import DSpaceAddressError
from dspace import DSpaceApiError
from dspace import DSpaceApiObject
from dspace import DSpaceAuthenticationError
from dspace import DSpaceClient
from dspace import DSpaceCollection
from dspace import DSpaceCommunity
from dspace import DSpaceEPerson
from dspace import DSpaceEPersonGroup
from dspace import DSpaceItem
from dspace import DSpaceItemTemplate
from dspace import DSpaceSessionExpiredError
from dspace import EndpointGroup
from dspace import Link
from dspace import LoginMethod
from dspace import MetadataPatch
from dspace import PatchOperation


def test_works_outside_the_repository_folder(server, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    client = DSpaceClient(server.url)
    assert client.api_info.dspaceVersion == "DSpace 10.2"
    assert server.last["headers"]["User-Agent"].startswith("dspace-client ")


@pytest.mark.parametrize(
    "status, headers, body, message",
    [
        (200, {}, b"<html></html>", "is not a DSpace REST API"),
        (200, {}, b"[1]", "is not a DSpace REST API"),
        (200, {}, b'{"name": "other"}', "is not a DSpace REST API"),
        (404, {}, b"<html></html>", "There is no DSpace REST API at"),
        (301, {"Location": "https://example.org/server/api"}, b"", "sends to https://example.org/server/api"),
        (500, {}, b"broken", "500"),
    ],
)
def test_address_of_something_else(monkeypatch, server, status, headers, body, message):
    closed = []
    for client, method in (httpx.Client, "close"), (httpx.AsyncClient, "aclose"):
        monkeypatch.setattr(client, method, _noting(getattr(client, method), closed))
    server.only_answer = (status, headers, body)
    with pytest.raises(DSpaceApiError if status == 500 else DSpaceAddressError, match=message):
        DSpaceClient(server.url)
    assert len(closed) == 1


def _noting(close, closed):
    def closing(self):
        closed.append(self)
        return close(self)

    return closing


def test_server_url_without_trailing_slash(server):
    client = DSpaceClient(server.url.rstrip("/"))
    assert client.get_items().page.totalElements == 1


@pytest.mark.parametrize(
    "method, key, model",
    [
        ("get_communities", "communities", DSpaceCommunity),
        ("get_collections", "collections", DSpaceCollection),
        ("get_items", "items", DSpaceItem),
        ("get_eperson_groups", "groups", DSpaceEPersonGroup),
        ("get_epeople", "epersons", DSpaceEPerson),
    ],
)
def test_lists(logged_in, method, key, model):
    page = getattr(logged_in, method)()
    objects = getattr(page.embedded, key)
    assert [type(o) for o in objects] == [model]
    assert objects[0].metadata["dc.title"][0].value == "Test object"


def test_eperson_who_never_logged_in(logged_in):
    person = logged_in.get_epeople().embedded.epersons[0]
    assert person.canLogIn is True
    assert person.lastActive is None


def test_add_subgroup_sends_a_uri_list(server, logged_in):
    assert logged_in.add_subgroup("parent", "child") is True
    assert server.last["headers"]["Content-Type"] == "text/uri-list"
    assert server.last["body"].decode() == f"{server.url}api/eperson/groups/child"


def test_writes(logged_in):
    patch = MetadataPatch(op=PatchOperation.REMOVE, path="/metadata/dc.title")
    template = logged_in.create_item_template("c")
    assert isinstance(template, DSpaceItemTemplate)
    template.uuid = "t"
    assert isinstance(logged_in.update_item_template(template, [patch]), DSpaceItemTemplate)
    logged_in.delete_item_template("t")
    role = logged_in.create_collection_role("c", EndpointGroup.WORKFLOW_REVIEWER)
    assert isinstance(role, DSpaceEPersonGroup)
    assert logged_in.delete_group("c", EndpointGroup.ADMIN) is True
    assert logged_in.remove_subgroup("parent", "child") is True


@pytest.mark.parametrize("source", [{"from": "/metadata/dc.title/1"}, {"from_field": "/metadata/dc.title/1"}])
def test_move_patch_uses_the_from_field(server, logged_in, source):
    patch = MetadataPatch(op=PatchOperation.MOVE, path="/metadata/dc.title/0", **source)
    collection = DSpaceCollection(type="collection", id="c", archivedItemsCount=0)
    logged_in.update_collection_metadata(collection, [patch])
    assert json.loads(server.last["body"]) == [
        {"op": "move", "path": "/metadata/dc.title/0", "from": "/metadata/dc.title/1"}
    ]


@pytest.mark.parametrize("lazy_csrf", [False, True])
def test_login(server, lazy_csrf):
    server.lazy_csrf = lazy_csrf
    client = DSpaceClient(server.url)
    client.login("user@example.org", "secret")
    client.get_items()
    assert server.last["headers"]["Authorization"].startswith("Bearer ")


def test_login_with_a_wrong_password(client):
    with pytest.raises(DSpaceAuthenticationError):
        client.login("user@example.org", "wrong")


# The format of getWwwAuthenticateHeaderValue in DSpace, with every method it has
ALL_LOGIN_METHODS = ", ".join(
    [
        'password realm="DSpace REST API"',
        'ldap realm="DSpace REST API"',
        'ip realm="DSpace REST API"',
        'shibboleth realm="DSpace REST API", location="https://dspace.example.org/Shibboleth.sso/Login?target=https%3A%2F%2F'
        'dspace.example.org"',
        'oidc realm="DSpace REST API", location="https://idp.example.org/auth?client_id=dspace&response_type=code&'
        'scope=openid email profile&redirect_uri=https%3A%2F%2Fdspace.example.org%2Fserver%2Fapi%2Fauthn%2Foidc"',
        'orcid realm="DSpace REST API", location="https://orcid.org/oauth/authorize?client_id=APP-1&scope=/authenticate"',
        'saml realm="DSpace REST API", location="https://dspace.example.org/server/saml2/authenticate/auth0"',
    ]
)


def test_login_methods(server, client):
    server.login_methods = ALL_LOGIN_METHODS
    methods = {m.name: m.location for m in client.get_login_methods()}
    assert list(methods) == ["password", "ldap", "ip", "shibboleth", "oidc", "orcid", "saml"]
    assert methods["password"] is methods["ldap"] is methods["ip"] is None
    assert methods["oidc"].startswith("https://idp.example.org/auth?")
    assert methods["oidc"].endswith("%2Fapi%2Fauthn%2Foidc")


def test_login_methods_while_logged_in(logged_in, server):
    assert logged_in.get_login_methods() == [LoginMethod(name="password")]
    logged_in.get_items()
    assert "Authorization" in server.last["headers"]


@pytest.mark.parametrize("prefix", ["", "Bearer "])
def test_login_with_a_token_from_the_browser(server, client, prefix):
    client.login_with_token(prefix + server.new_token())
    client.get_items()
    assert server.last["headers"]["Authorization"].startswith("Bearer ")


def test_login_with_an_invalid_token(server, client):
    with pytest.raises(DSpaceAuthenticationError):
        client.login_with_token("invalid")
    client.get_items()
    assert "Authorization" not in server.last["headers"]


def test_keeps_the_csrf_token_sent_with_an_error(server, logged_in):
    server.rotate_csrf = True
    with pytest.raises(DSpaceApiError):
        logged_in.get_group("missing")
    assert logged_in.add_subgroup("parent", "child") is True


def test_short_lived_token_is_refreshed_before_each_request(server, client):
    server.token_lifetime = 240  # less than the default refresh window of 5 minutes
    client.login("user@example.org", "secret")
    client.get_items()
    client.get_items()
    assert server.count("POST", "/server/api/authn/login") == 3


def test_long_lived_token_is_not_refreshed(server, logged_in):
    logged_in.get_items()
    assert server.count("POST", "/server/api/authn/login") == 1


def test_expired_session(server, client):
    server.token_lifetime = 1
    client.login("user@example.org", "secret")
    time.sleep(1.1)
    with pytest.raises(DSpaceSessionExpiredError):
        client.get_items()


def test_api_error_carries_the_server_message(client):
    with pytest.raises(DSpaceApiError, match="Not found") as info:
        client.get_group("missing")
    assert info.value.dspace_error.status == 404
    assert client.get_last_execution_error() == info.value.dspace_error


def test_error_that_is_not_json(server, client):
    with pytest.raises(DSpaceApiError) as info:
        client.get_by_link(DSpaceApiObject, Link(href=f"{server.url}api/proxy-error"))
    assert info.value.dspace_error.status == 502


def test_logout(server, logged_in):
    logged_in.logout()
    assert server.last["path"] == "/server/api/authn/logout"
    logged_in.get_items()
    assert "Authorization" not in server.last["headers"]


def test_context_manager_closes_the_connection(server):
    with DSpaceClient(server.url) as client:
        client.get_items()
    with pytest.raises(RuntimeError):
        client.get_items()


def test_does_not_configure_logging_for_the_application():
    assert all(isinstance(h, logging.NullHandler) for h in logging.getLogger("dspace._http").handlers)
