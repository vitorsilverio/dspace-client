import datetime
import logging
import re
import time
import urllib.parse
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version
from typing import TypeVar

import jwt
from httpx import Client
from httpx import Response
from pydantic import BaseModel

from dspace.dspace_objects import DSpaceApiObject
from dspace.dspace_objects import DSpaceCollection
from dspace.dspace_objects import DSpaceEPersonGroup
from dspace.dspace_objects import DSpaceError
from dspace.dspace_objects import DSpaceItemTemplate
from dspace.dspace_objects import DSpaceResponsePage
from dspace.dspace_objects import EndpointGroup
from dspace.dspace_objects import Link
from dspace.dspace_objects import LoginMethod
from dspace.dspace_objects import MetadataPatch
from dspace.exceptions import DSpaceApiError
from dspace.exceptions import DSpaceAuthenticationError
from dspace.exceptions import DSpaceSessionExpiredError

log = logging.getLogger(__name__)
log.addHandler(logging.NullHandler())

T = TypeVar("T")


def _user_agent() -> str:
    try:
        return f"dspace-client {version('dspace-client')}"
    except PackageNotFoundError:
        return "dspace-client (not installed)"


class DSpaceClient:
    def __init__(self, server: str, refresh_token_time: int = 5):
        # urljoin drops the last path segment ("server") when there is no trailing slash
        self.__base_url = server.rstrip("/") + "/"
        self.__client = Client(headers={"User-Agent": _user_agent()})
        self.__error = None
        self.__refresh_token_time = refresh_token_time
        self.api_info = self.api()

    def __enter__(self) -> "DSpaceClient":
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        self.__client.close()

    def get_login_methods(self) -> list[LoginMethod]:
        """List the login methods enabled on the server."""
        request = self.__client.build_request("GET", self.__url("api/authn/status"))
        # The server only lists them to users who are not logged in
        request.headers.pop("Authorization", None)
        response = self.__client.send(request)
        self.__check_response(response)
        methods = re.findall(
            r'([\w-]+) realm="[^"]*"(?:,? *location="([^"]*)")?', response.headers.get("WWW-Authenticate", "")
        )
        return [LoginMethod(name=name, location=location or None) for name, location in methods]

    def login(self, username: str, password: str):
        """Log in with a user name and password, whether DSpace itself or LDAP checks them."""
        self.__ensure_xsrf_token()
        response = self.__client.post(self.__url("api/authn/login"), data={"user": username, "password": password})
        self.__save_xsrf_token(response)
        if response.status_code != 200:
            raise DSpaceAuthenticationError()
        self.__client.headers["Authorization"] = response.headers["Authorization"]

    def login_with_token(self, token: str):
        """Continue a session started elsewhere, such as a Shibboleth, OIDC, ORCID or SAML login in a browser.

        After those logins DSpace leaves the token in the ``Authorization-cookie`` cookie.
        """
        self.__ensure_xsrf_token()
        response = self.__client.post(
            self.__url("api/authn/login"), headers={"Authorization": f"Bearer {token.removeprefix('Bearer ')}"}
        )
        self.__save_xsrf_token(response)
        if response.status_code != 200:
            raise DSpaceAuthenticationError()
        self.__client.headers["Authorization"] = response.headers["Authorization"]

    def logout(self):
        """End the session. DSpace ends every other session of the same user too."""
        self.__request("POST", "api/authn/logout")
        self.__client.headers.pop("Authorization", None)

    def __url(self, path: str) -> str:
        return urllib.parse.urljoin(self.__base_url, path)

    def __ensure_xsrf_token(self):
        # DSpace 8.0-8.2 and 9.0-9.1 only send the token when it is asked for
        if "X-XSRF-TOKEN" not in self.__client.headers:
            self.__save_xsrf_token(self.__client.get(self.__url("api/security/csrf")))

    def __save_xsrf_token(self, response: Response):
        token = response.headers.get("DSPACE-XSRF-TOKEN") or response.cookies.get("DSPACE-XSRF-COOKIE")
        if token:
            self.__client.headers["X-XSRF-TOKEN"] = token

    def __refresh_token(self):
        auth = self.__client.headers.get("Authorization")
        if not auth:
            return
        jwt_token = jwt.decode(auth[len("Bearer ") :], options={"verify_signature": False})
        seconds_left = jwt_token["exp"] - time.time()
        if seconds_left <= 0:
            log.error("Session Expired: Cannot refresh token")
            raise DSpaceSessionExpiredError()
        if seconds_left < self.__refresh_token_time * 60:
            response = self.__client.post(self.__url("api/authn/login"))
            self.__check_response(response)
            self.__client.headers["Authorization"] = response.headers["Authorization"]

    def __check_response(self, response: Response):
        self.__save_xsrf_token(response)
        if response.status_code >= 400:
            error = self.__parse_error(response)
            log.error(error)
            self.__error = error
            raise DSpaceApiError(error)
        self.__error = None

    @staticmethod
    def __parse_error(response: Response) -> DSpaceError:
        try:
            return DSpaceError(**response.json())
        except (ValueError, TypeError):
            # Not the DSpace error format, e.g. an HTML page from a proxy in front of it
            return DSpaceError(
                timestamp=datetime.datetime.now(datetime.timezone.utc),
                status=response.status_code,
                error=response.reason_phrase,
                message=response.text[:500],
                path=response.url.path,
            )

    def __request(self, method: str, path: str, **kwargs) -> Response:
        self.__refresh_token()
        if method != "GET":
            self.__ensure_xsrf_token()
        response = self.__client.request(method, self.__url(path), **kwargs)
        self.__check_response(response)
        return response

    def api(self) -> DSpaceApiObject:
        return self.__fetch_object(DSpaceApiObject, "api")

    def __fetch_dspace_page(self, path: str, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        response = self.__request("GET", path, params={"size": size, "page": page})
        return DSpaceResponsePage(**response.json())

    def __fetch_object(self, object_type: type[T], path: str) -> T:
        return object_type(**self.__request("GET", path).json())

    def __create_object(self, object_type: type[T], path: str, obj: BaseModel | None = None) -> T:
        object_json = obj.model_dump(mode="json", by_alias=True, exclude_none=True) if obj else {}
        return object_type(**self.__request("POST", path, json=object_json).json())

    def __update_metadata(self, object_type: type[T], path: str, metadata_patches: list[MetadataPatch]) -> T:
        patches = [patch.model_dump(mode="json", by_alias=True, exclude_none=True) for patch in metadata_patches]
        return object_type(**self.__request("PATCH", path, json=patches).json())

    def get_communities(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        return self.__fetch_dspace_page("api/core/communities", page, size)

    def get_collections(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        return self.__fetch_dspace_page("api/core/collections", page, size)

    def get_items(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        return self.__fetch_dspace_page("api/core/items", page, size)

    def get_eperson_groups(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        return self.__fetch_dspace_page("api/eperson/groups", page, size)

    def get_epeople(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        return self.__fetch_dspace_page("api/eperson/epersons", page, size)

    def get_item_template(self, uuid: str) -> DSpaceItemTemplate:
        return self.__fetch_object(DSpaceItemTemplate, f"api/core/itemtemplates/{uuid}")

    def get_group(self, uuid: str) -> DSpaceEPersonGroup:
        return self.__fetch_object(DSpaceEPersonGroup, f"api/eperson/groups/{uuid}")

    def get_by_link(self, object_type: type[T], link: Link) -> T:
        return self.__fetch_object(object_type, link.href)

    def create_item_template(self, collection: DSpaceCollection | str) -> DSpaceItemTemplate:
        if isinstance(collection, DSpaceCollection):
            collection = collection.uuid
        return self.__create_object(DSpaceItemTemplate, f"api/core/collections/{collection}/itemtemplate")

    def create_collection_role(
        self, collection: DSpaceCollection | str, role_endpoint: EndpointGroup
    ) -> DSpaceEPersonGroup:
        if isinstance(collection, DSpaceCollection):
            collection = collection.uuid
        return self.__create_object(DSpaceEPersonGroup, f"api/core/collections/{collection}/{role_endpoint}")

    def update_item_template(
        self, item_template: DSpaceItemTemplate, metadata_patches: list[MetadataPatch]
    ) -> DSpaceItemTemplate:
        return self.__update_metadata(
            DSpaceItemTemplate, f"api/core/itemtemplates/{item_template.uuid}", metadata_patches
        )

    def update_collection_metadata(self, collection: DSpaceCollection, metadata_patches: list[MetadataPatch]):
        return self.__update_metadata(DSpaceCollection, f"api/core/collections/{collection.id}", metadata_patches)

    def delete_item_template(self, uuid: str):
        self.__request("DELETE", f"api/core/itemtemplates/{uuid}")

    def delete_group(self, uuid: str, role_endpoint: EndpointGroup, timeout: int = 60):
        response = self.__request("DELETE", f"api/core/collections/{uuid}/{role_endpoint}", timeout=timeout)
        return response.status_code == 204

    def add_subgroup(
        self, group_parent: DSpaceEPersonGroup | str, group_child: DSpaceEPersonGroup | str, timeout: int = 60
    ) -> bool:
        if isinstance(group_parent, DSpaceEPersonGroup):
            group_parent = group_parent.uuid
        if isinstance(group_child, DSpaceEPersonGroup):
            group_child = group_child.uuid
        response = self.__request(
            "POST",
            f"api/eperson/groups/{group_parent}/subgroups",
            content=self.__url(f"api/eperson/groups/{group_child}"),
            headers={"Content-Type": "text/uri-list"},
            timeout=timeout,
        )
        return response.status_code == 204

    def remove_subgroup(
        self, group_parent: DSpaceEPersonGroup | str, group_child: DSpaceEPersonGroup | str, timeout: int = 60
    ) -> bool:
        if isinstance(group_parent, DSpaceEPersonGroup):
            group_parent = group_parent.uuid
        if isinstance(group_child, DSpaceEPersonGroup):
            group_child = group_child.uuid
        response = self.__request(
            "DELETE", f"api/eperson/groups/{group_parent}/subgroups/{group_child}", timeout=timeout
        )
        return response.status_code == 204

    def get_last_execution_error(self) -> DSpaceError | None:
        return self.__error
