import datetime
import logging
import mimetypes
import re
import time
import urllib.parse
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version
from pathlib import Path
from typing import Any
from typing import BinaryIO
from typing import Self
from typing import TypeVar

import jwt
from httpx import Client
from httpx import Response
from pydantic import BaseModel

from dspace import _browser
from dspace.dspace_objects import DSpaceApiObject
from dspace.dspace_objects import DSpaceError
from dspace.dspace_objects import DSpaceResponsePage
from dspace.dspace_objects import Link
from dspace.dspace_objects import LoginMethod
from dspace.dspace_objects import Metadata
from dspace.dspace_objects import MetadataPatch
from dspace.dspace_objects import SearchResults
from dspace.exceptions import DSpaceAddressError
from dspace.exceptions import DSpaceApiError
from dspace.exceptions import DSpaceAuthenticationError
from dspace.exceptions import DSpaceSessionExpiredError

log = logging.getLogger(__name__)
log.addHandler(logging.NullHandler())

T = TypeVar("T")

# What most methods accept to say which object they are about: the object itself or its uuid or id
Ref = BaseModel | str | int
# Metadata by field. A plain text is short for one value without a language
MetadataInput = dict[str, "str | Metadata | list[str | Metadata]"]

# Since DSpace 10, a field with values in the language of the reader comes without the ones in other languages, unless
# the request has this. Older versions hide none, and refuse it
ALL_LANGUAGES = {"projection": "allLanguages"}
# The groups of addresses that answer with metadata
WITH_METADATA = re.compile(r"/api/(authz|core|discover|eperson|submission|versioning|workflow)/")

# A file to upload: its path, its content or an open file
FileInput = str | Path | bytes | BinaryIO


def _user_agent() -> str:
    try:
        return f"dspace-client {version('dspace-client')}"
    except PackageNotFoundError:
        return "dspace-client (not installed)"


class DSpaceHttp:
    """Requests, login and the other things that every group of endpoints needs."""

    def __init__(self, server: str, refresh_token_time: int = 5, timeout: float = 60):
        # urljoin drops the last path segment ("server") when there is no trailing slash
        self.__base_url = server.rstrip("/") + "/"
        self.__client = Client(headers={"User-Agent": _user_agent()}, timeout=timeout)
        self.__error = None
        self.__refresh_token_time = refresh_token_time
        self.__acting_as = ContextVar("acting_as", default=None)
        # Whether the server hides languages. None is not known yet
        self.__hides_languages = None

    def _connect(self):
        try:
            self.api_info = self.__find_api()
        except BaseException:
            # Nobody gets the client, so nobody else can close it
            self.close()
            raise

    def __find_api(self) -> DSpaceApiObject:
        address = self._url("api")
        try:
            response = self._request("GET", "api")
        except DSpaceApiError as error:
            if error.dspace_error.status == 404:
                raise DSpaceAddressError(f"There is no DSpace REST API at {address}") from error
            raise
        if response.is_redirect:
            raise DSpaceAddressError(f"{address} sends to {response.headers.get('Location')}. Use that address instead")
        try:
            return DSpaceApiObject(**response.json())
        except (ValueError, TypeError) as error:
            raise DSpaceAddressError(f"What is at {address} is not a DSpace REST API") from error

    def close(self):
        """Close the connections to the server. Leaving a ``with`` block does the same."""
        self.__client.close()

    def get_login_methods(self) -> list[LoginMethod]:
        """List the login methods enabled on the server."""
        request = self.__client.build_request("GET", self._url("api/authn/status"))
        # The server only lists them to users who are not logged in
        request.headers.pop("Authorization", None)
        response = self.__client.send(request)
        self._check_response(response)
        methods = re.findall(
            r'([\w-]+) realm="[^"]*"(?:,? *location="([^"]*)")?', response.headers.get("WWW-Authenticate", "")
        )
        return [LoginMethod(name=name, location=location or None) for name, location in methods]

    def login(self, username: str, password: str):
        """Log in with a user name and password, whether DSpace itself or LDAP checks them."""
        self._ensure_xsrf_token()
        response = self.__client.post(self._url("api/authn/login"), data={"user": username, "password": password})
        self._save_xsrf_token(response)
        if response.status_code != 200:
            raise DSpaceAuthenticationError()
        self.__client.headers["Authorization"] = response.headers["Authorization"]

    def login_with_token(self, token: str):
        """Continue a session started elsewhere, such as a Shibboleth, OIDC, ORCID or SAML login in a browser.

        After those logins DSpace leaves the token in the ``Authorization-cookie`` cookie. ``login_with_browser`` does
        all of it.
        """
        self._ensure_xsrf_token()
        response = self.__client.post(
            self._url("api/authn/login"), headers={"Authorization": f"Bearer {token.removeprefix('Bearer ')}"}
        )
        self._save_xsrf_token(response)
        if response.status_code != 200:
            raise DSpaceAuthenticationError()
        self.__client.headers["Authorization"] = response.headers["Authorization"]

    def login_with_browser(
        self, method: str | None = None, browser: str = "chrome", timeout: float = 300, headless: bool = False
    ):
        """Log in through Shibboleth, OIDC, ORCID or SAML, in a browser window that opens for it and closes by itself.

        method is only needed when the server has more than one of them. browser is "chrome" or "msedge" to use the one
        on the computer, or "chromium", "firefox" or "webkit" after ``playwright install``. Needs
        ``pip install dspace-client[browser]``. The window starts without the user's saved logins, and this library
        never sees the password.

        Raises DSpaceAuthenticationError, with the reason, when the server refuses the login, when the window is closed,
        and after timeout seconds.
        """
        methods = {login.name: login.location for login in self.get_login_methods() if login.location}
        if method is None and len(methods) == 1:
            method = next(iter(methods))
        if method not in methods:
            raise ValueError(
                f"method must be one of the server's browser logins: {', '.join(methods) or 'it has none'}"
            )
        # The server can call itself by another address than the one used to reach it
        servers = tuple(address.rstrip("/") + "/" for address in (self._url(""), self.api_info.dspaceServer))
        self.login_with_token(_browser.wait_for_token(methods[method], servers, browser, timeout, headless))

    @contextmanager
    def acting_as(self, user: Ref) -> Iterator[Self]:
        """Do what is inside the ``with`` block as another user.

        Only administrators can, and only on servers that allow it (``webui.user.assumelogin``). What other threads or
        tasks do with the client at the same time stays as it was.
        """
        before = self.__acting_as.set(ref_id(user))
        try:
            yield self
        finally:
            self.__acting_as.reset(before)

    def logout(self):
        """End the session. DSpace ends every other session of the same user too."""
        self._request("POST", "api/authn/logout")
        self.__client.headers.pop("Authorization", None)

    def _url(self, path: str) -> str:
        """The address of a path, or of a link that the server sent.

        Links start with the address that the server is configured with, which can differ from the one used to
        reach it. Going back to the known address also keeps the login token from being sent anywhere else.
        """
        if "://" in path and not path.startswith(self.__base_url):
            _, separator, rest = path.partition("/api/")
            if not separator:
                raise ValueError(f"Not a link to the DSpace REST API: {path}")
            path = f"api/{rest}"
        return urllib.parse.urljoin(self.__base_url, path)

    def _ensure_xsrf_token(self):
        # DSpace 8.0-8.2 and 9.0-9.1 only send the token when it is asked for
        if "X-XSRF-TOKEN" not in self.__client.headers:
            self._save_xsrf_token(self.__client.get(self._url("api/security/csrf")))

    def _save_xsrf_token(self, response: Response):
        token = response.headers.get("DSPACE-XSRF-TOKEN") or response.cookies.get("DSPACE-XSRF-COOKIE")
        if token:
            self.__client.headers["X-XSRF-TOKEN"] = token

    def _refresh_token(self):
        auth = self.__client.headers.get("Authorization")
        if not auth:
            return
        jwt_token = jwt.decode(auth[len("Bearer ") :], options={"verify_signature": False})
        seconds_left = jwt_token["exp"] - time.time()
        if seconds_left <= 0:
            log.error("Session Expired: Cannot refresh token")
            raise DSpaceSessionExpiredError()
        if seconds_left < self.__refresh_token_time * 60:
            response = self.__client.post(self._url("api/authn/login"))
            self._check_response(response)
            self.__client.headers["Authorization"] = response.headers["Authorization"]

    def _check_response(self, response: Response):
        self._save_xsrf_token(response)
        if response.status_code >= 400:
            error = self._parse_error(response)
            log.error(error)
            self.__error = error
            raise DSpaceApiError(error)
        self.__error = None

    @staticmethod
    def _parse_error(response: Response) -> DSpaceError:
        try:
            return DSpaceError(**response.json())
        except (ValueError, TypeError):
            # Not the DSpace error format, e.g. an HTML page from a proxy in front of it
            return DSpaceError(
                timestamp=datetime.datetime.now(datetime.UTC),
                status=response.status_code,
                error=response.reason_phrase,
                message=response.text[:500],
                path=response.url.path,
            )

    def _request(self, method: str, path: str, **kwargs) -> Response:
        self._refresh_token()
        if method != "GET":
            self._ensure_xsrf_token()
        url = self._url(path)
        if method != "DELETE" and WITH_METADATA.search(url):
            url, kwargs = self.__in_all_languages(url, kwargs)
        response = self.__client.request(method, url, **self.__as_user(kwargs))
        self._check_response(response)
        return response

    def __in_all_languages(self, url: str, options: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        """Ask for the values in every language. Writing back only some of them would delete the others."""
        params = options.get("params") or {}
        if "projection" in params or "projection=" in url or not self._server_hides_languages():
            return url, options
        if "?" in url and not params:
            # A link to another page. With params, it would lose the ones that it has
            return f"{url}&{urllib.parse.urlencode(ALL_LANGUAGES)}", options
        return url, {**options, "params": {**params, **ALL_LANGUAGES}}

    def _server_hides_languages(self) -> bool:
        """Whether it is DSpace 10 or later, which also brought the security levels of metadata."""
        if self.__hides_languages is None:
            response = self.__client.get(self._url("api/core/sites"), params=ALL_LANGUAGES)
            self._save_xsrf_token(response)
            if response.status_code in (200, 400):
                self.__hides_languages = response.status_code == 200
            else:
                # Some servers show nothing to who is not logged in
                version = re.match(r"DSpace (\d+)", self.api_info.dspaceVersion or "")
                self.__hides_languages = version is not None and int(version[1]) >= 10
        return self.__hides_languages

    def __as_user(self, options: dict[str, Any]) -> dict[str, Any]:
        """The options of a request, with the user of ``acting_as``."""
        user = self.__acting_as.get()
        if user is None:
            return options
        return {**options, "headers": {**(options.get("headers") or {}), "X-On-Behalf-Of": user}}

    @contextmanager
    def _stream(self, path: str) -> Iterator[Response]:
        """Open a file on the server without reading it all."""
        self._refresh_token()
        # The server can send the reader to where the files are stored. The login token doesn't go along to another site
        with self.__client.stream("GET", self._url(path), **self.__as_user({"follow_redirects": True})) as response:
            if response.status_code >= 400:
                response.read()
            self._check_response(response)
            yield response

    def api(self) -> DSpaceApiObject:
        """What the server says about itself, such as its name and version. ``api_info`` has it already."""
        return self._get(DSpaceApiObject, "api")

    def _get_page(
        self, path: str, page: int = 0, size: int = 20, sort: str | None = None, **params: Any
    ) -> DSpaceResponsePage:
        params = {"page": page, "size": size, "sort": sort, **params}
        # 0 is the default page, and the server refuses it together with startsWith
        params = {name: value for name, value in params.items() if value is not None and (name, value) != ("page", 0)}
        return DSpaceResponsePage(**self._request("GET", path, params=params).json())

    def _get(self, object_type: type[T], path: str, **params: Any) -> T:
        return object_type(**self._request("GET", path, params=_without_none(params) or None).json())

    def _get_optional(self, object_type: type[T], path: str, **params: Any) -> T | None:
        """For things that may not exist, where the server answers 204 No Content."""
        response = self._request("GET", path, params=_without_none(params) or None)
        return object_type(**response.json()) if response.content else None

    def _post(self, object_type: type[T], path: str, obj: BaseModel | dict | None = None, **params: Any) -> T:
        response = self._request("POST", path, json=_to_json(obj or {}), params=_without_none(params) or None)
        return object_type(**response.json())

    def _put(self, object_type: type[T], path: str, obj: BaseModel | dict) -> T:
        # DSpace 7 and 8 refuse an object that comes back with its links
        body = {name: value for name, value in _to_json(obj).items() if name != "_links"}
        return object_type(**self._request("PUT", path, json=body).json())

    def _patch(self, object_type: type[T], path: str, patches: list[MetadataPatch]) -> T:
        return object_type(**self._request("PATCH", path, json=_with_security_levels(patches)).json())

    def _send_links(self, method: str, path: str, *targets: str, **params: Any) -> Response:
        """Associate objects, which the server expects as a list of their addresses."""
        return self._request(
            method,
            path,
            content="\n".join(self._url(target) for target in targets),
            headers={"Content-Type": "text/uri-list"},
            params=_without_none(params) or None,
        )

    def get_by_link(self, object_type: type[T], link: Link) -> T:
        """Follow a link of an object.

        For example ``client.get_by_link(DSpaceBundle, bitstream.links["bundle"])``.
        """
        return self._get(object_type, link.href)

    def iterate(self, page: DSpaceResponsePage | SearchResults) -> Iterator[Any]:
        """Go through every result, from this page to the last one, asking for the next pages as needed.

        For example ``for item in client.iterate(client.get_items(size=100))``.
        """
        while True:
            for obj in page.objects:  # noqa: UP028 (async code, which is made from this, has no yield from)
                yield obj
            following = page.links.get("next")
            if following is None:
                return
            page = self.get_by_link(type(page), following)

    def get_last_execution_error(self) -> DSpaceError | None:
        """The error of the last request, or None when it worked. ``DSpaceApiError`` has it too."""
        return self.__error


def _without_none(params: dict[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in params.items() if value is not None}


def _to_json(obj: BaseModel | dict) -> dict:
    if isinstance(obj, BaseModel):
        return obj.model_dump(mode="json", by_alias=True, exclude_none=True)
    return obj


def _with_security_levels(patches: list[MetadataPatch]) -> list[dict[str, Any]]:
    """The body of a PATCH, in which every value keeps its security level.

    The server forgets the level of a value that it puts at the start of a field, and everyone would see it. Replacing
    that value, in the same request, sets the level.
    """
    result = []
    for patch in map(_to_json, patches):
        result.append(patch)
        parts, value = patch["path"].split("/"), patch.get("value")
        value = value[0] if isinstance(value, list) and value else value
        if parts[1:2] != ["metadata"] or not isinstance(value, dict) or "securityLevel" not in value:
            continue
        if patch["op"] == "add" and parts[3:] != ["-"] or patch["op"] == "replace" and len(parts) == 3:
            result.append({"op": "replace", "path": f"/metadata/{parts[2]}/0", "value": value})
    return result


def ref_id(ref: Ref) -> str:
    """The identifier to use in a path."""
    if isinstance(ref, BaseModel):
        ref = getattr(ref, "uuid", None) or getattr(ref, "id", None)
        if ref is None:
            raise ValueError("The object has no uuid or id")
    return urllib.parse.quote(str(ref), safe="")


def metadata_json(metadata: MetadataInput) -> dict[str, list[dict]]:
    """Write metadata as the server expects it, from any of the forms in MetadataInput."""
    result = {}
    for name, values in metadata.items():
        values = values if isinstance(values, list) else [values]
        values = [Metadata(value=value) if isinstance(value, str) else value for value in values]
        result[name] = [_to_json(value) for value in values]
    return result


@contextmanager
def file_part(file: FileInput, name: str | None = None) -> Iterator[tuple[str, bytes | BinaryIO, str]]:
    """The name, content and type of a file, as a part of a request."""
    if isinstance(file, str | Path):
        with Path(file).open("rb") as opened, file_part(opened, name or Path(file).name) as part:
            yield part
        return
    name = name or Path(str(getattr(file, "name", ""))).name
    if not name:
        raise ValueError("A name is required for a file that does not have one")
    yield name, file, mimetypes.guess_type(name)[0] or "application/octet-stream"


def new_object_json(metadata: MetadataInput, **properties: Any) -> dict[str, Any]:
    """The body to create an object. Its name comes from the title."""
    values = metadata_json(metadata)
    title = values.get("dc.title") or [{"value": None}]
    return {"name": title[0]["value"], "metadata": values, **properties}
