"""A small in-memory DSpace server, so the tests run offline.

It copies what matters from the real backend: the ``/server`` context path, the
CSRF cookie/header pair, the JWT login and the content type of uri-list requests.
"""

import json
import re
import threading
import time
import uuid
from dataclasses import dataclass
from dataclasses import field
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import jwt
import pytest

import dspace

KEY = "k" * 32


def pytest_addoption(parser):
    parser.addoption("--async", action="store_true", help="run the tests with AsyncDSpaceClient")
    parser.addoption("--requests", metavar="FILE", help="write what is asked of the server to a file")


def pytest_configure(config):
    # Before the tests are read, so that they all find this client in place of the other one
    if config.getoption("--async"):
        from blocking import BlockingClient

        dspace.DSpaceClient = BlockingClient
    if path := config.getoption("--requests"):
        write_requests(Path(path).open("w", buffering=1))


def write_requests(file):
    """Write the method and address of every request, for scripts/check_coverage.py."""

    def noting(send):
        def sending(self, request, **kwargs):
            print(request.method, request.url.raw_path.decode().removeprefix("/server"), file=file)
            return send(self, request, **kwargs)

        return sending

    httpx.Client.send = noting(httpx.Client.send)
    httpx.AsyncClient.send = noting(httpx.AsyncClient.send)


DSO = {
    "id": "0b5f4b5e-0000-4000-8000-000000000001",
    "uuid": "0b5f4b5e-0000-4000-8000-000000000001",
    "name": "Test object",
    "handle": "123456789/1",
    "metadata": {
        "dc.title": [{"value": "Test object", "language": None, "authority": None, "confidence": -1, "place": 0}]
    },
    "_links": {"self": {"href": "http://localhost/server/api"}},
}
COLLECTION = {**DSO, "archivedItemsCount": 1, "type": "collection"}
LISTS = {
    "/server/api/core/communities": ("communities", {**DSO, "archivedItemsCount": 1, "type": "community"}),
    "/server/api/core/collections": ("collections", COLLECTION),
    "/server/api/core/items": (
        "items",
        {
            **DSO,
            "inArchive": True,
            "discoverable": True,
            "withdrawn": False,
            "lastModified": "2026-01-01T00:00:00.000+00:00",
            "entityType": None,
            "type": "item",
        },
    ),
    "/server/api/eperson/groups": ("groups", {**DSO, "permanent": False, "type": "group"}),
    "/server/api/eperson/epersons": (
        "epersons",
        {
            **DSO,
            "netid": None,
            "lastActive": None,
            "canLogIn": True,
            "email": "someone@example.org",
            "requireCertificate": False,
            "selfRegistered": False,
            "type": "eperson",
        },
    ),
}
TEMPLATE = {**DSO, "type": "itemtemplate"}
WRITES = {
    "POST": {
        "/server/api/core/collections/c/itemtemplate": TEMPLATE,
        "/server/api/core/collections/c/workflowGroups/reviewer": {**DSO, "permanent": False, "type": "group"},
    },
    "PATCH": {
        "/server/api/core/collections/c": COLLECTION,
        "/server/api/core/itemtemplates/t": TEMPLATE,
    },
    "DELETE": {
        "/server/api/core/itemtemplates/t": None,
        "/server/api/core/collections/c/adminGroup": None,
        "/server/api/eperson/groups/parent/subgroups/child": None,
    },
}


@dataclass
class FakeDSpace:
    url: str = ""
    # DSpace 8.0-8.2 and 9.0-9.1 do not send the CSRF token on ordinary GET requests
    lazy_csrf: bool = False
    token_lifetime: int = 1800
    # Replaces the CSRF token during the next request, as DSpace may do at any time
    rotate_csrf: bool = False
    # DSpace 10 and later leave out some languages, and accept a request for all of them
    hides_languages: bool = False
    login_methods: str = 'password realm="DSpace REST API"'
    # Answers that a test adds, by method and path. None is an answer without content
    replies: dict = field(default_factory=dict)
    # The status, headers and body of every answer, for something that is not a DSpace
    only_answer: tuple | None = None
    requests: list = field(default_factory=list)

    def new_token(self) -> str:
        return jwt.encode({"exp": int(time.time()) + self.token_lifetime}, KEY)

    @property
    def last(self) -> dict:
        return self.requests[-1]

    def count(self, method: str, path: str) -> int:
        return sum(r["method"] == method and r["path"] == path for r in self.requests)


def _handler(fake: FakeDSpace):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def _send(self, status, body=None, headers=None, content_type="application/hal+json"):
            data = b"" if body is None else body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            for name, value in {**self.csrf_headers, **(headers or {})}.items():
                self.send_header(name, value)
            if data:
                self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _error(self, status, message):
            self._send(
                status,
                {
                    "timestamp": "2026-01-01T00:00:00.000+00:00",
                    "status": status,
                    "error": "Error",
                    "message": message,
                    "path": self.path,
                },
            )

        def _has_valid_token(self):
            try:
                jwt.decode((self.headers.get("Authorization") or "")[len("Bearer ") :], KEY, algorithms=["HS256"])
            except jwt.InvalidTokenError:
                return False
            return True

        def _handle(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            path = self.path.split("?")[0]
            fake.requests.append(
                {
                    "method": self.command,
                    "path": path,
                    "query": parse_qs(self.path.partition("?")[2]),
                    "headers": dict(self.headers),
                    "body": body,
                }
            )
            match = re.search(r"DSPACE-XSRF-COOKIE=([^;]+)", self.headers.get("Cookie") or "")
            cookie = match[1] if match else None
            valid_csrf = cookie is not None and self.headers.get("X-XSRF-TOKEN") == cookie
            modifying = self.command != "GET"

            self.csrf_headers = {}
            if fake.only_answer:
                status, headers, content = fake.only_answer
                return self._send(status, content, headers, content_type="text/html")
            asked = path == "/server/api/security/csrf" or modifying
            if path.startswith("/server/") and (fake.rotate_csrf or not cookie and (asked or not fake.lazy_csrf)):
                fake.rotate_csrf = False
                token = str(uuid.uuid4())
                self.csrf_headers = {
                    "DSPACE-XSRF-TOKEN": token,
                    "Set-Cookie": f"DSPACE-XSRF-COOKIE={token}; Path=/server; HttpOnly",
                }

            if modifying and not valid_csrf:
                return self._error(403, "Access is denied. Invalid CSRF token.")
            if "projection=allLanguages" in self.path and not fake.hides_languages:
                return self._error(400, "Request is invalid or incorrect")
            if (self.command, path) in fake.replies:
                reply = fake.replies[self.command, path]
                return self._send(204 if reply is None else 200, reply)
            if path == "/server/api":
                return self._send(
                    200,
                    {
                        "dspaceUI": "http://localhost",
                        "dspaceName": "Fake DSpace",
                        "dspaceServer": fake.url,
                        "dspaceVersion": "DSpace 10.2",
                        "type": "root",
                        "_links": {},
                    },
                )
            if path == "/server/api/security/csrf":
                return self._send(204)
            if path == "/server/api/authn/login":
                if b"password=wrong" in body or not body and not self._has_valid_token():
                    return self._error(401, "Authentication failed")
                return self._send(200, headers={"Authorization": f"Bearer {fake.new_token()}"})
            if path == "/server/api/authn/status":
                headers = {} if self._has_valid_token() else {"WWW-Authenticate": fake.login_methods}
                links = {"eperson": {"href": f"{fake.url}api/authn/status/eperson"}}
                return self._send(200, {"okay": True, "authenticated": not headers, "_links": links}, headers)
            if path == "/server/api/authn/logout":
                return self._send(204)
            if path == "/server/api/pid/find":
                return self._send(302, headers={"Location": "http://other-name.example.org/server/api/core/items/i"})
            if path == "/server/api/proxy-error":
                return self._send(502, b"<html>Bad Gateway</html>", content_type="text/html")
            if path in LISTS and not modifying:
                key, obj = LISTS[path]
                return self._send(
                    200,
                    {
                        "_embedded": {key: [obj]},
                        "_links": {},
                        "page": {"size": 20, "totalElements": 1, "totalPages": 1, "number": 0},
                    },
                )
            if path.endswith("/subgroups") and self.command == "POST":
                if self.headers.get("Content-Type") != "text/uri-list":
                    return self._error(415, "Unsupported Media Type")
                return self._send(204)
            if path in WRITES.get(self.command, {}):
                body = WRITES[self.command][path]
                return self._send(204 if body is None else 200, body)
            return self._error(404, "Not found")

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _handle

    return Handler


@pytest.fixture
def server():
    fake = FakeDSpace()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _handler(fake))
    httpd.daemon_threads = True
    fake.url = f"http://127.0.0.1:{httpd.server_port}/server/"
    threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True).start()
    yield fake
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def client(server):
    return dspace.DSpaceClient(server.url)


@pytest.fixture
def logged_in(client):
    client.login("user@example.org", "secret")
    return client
