"""Users, groups and permissions."""

import datetime

from dspace import _browser
from dspace._http import DSpaceHttp
from dspace._http import MetadataInput
from dspace._http import Ref
from dspace._http import metadata_json
from dspace._http import ref_id
from dspace.dspace_objects import AuthenticationStatus
from dspace.dspace_objects import Authorization
from dspace.dspace_objects import DSpaceEPerson
from dspace.dspace_objects import DSpaceEPersonGroup
from dspace.dspace_objects import DSpaceItem
from dspace.dspace_objects import DSpaceObject
from dspace.dspace_objects import DSpaceResourcePolicy
from dspace.dspace_objects import DSpaceResponsePage
from dspace.dspace_objects import EndpointGroup
from dspace.dspace_objects import Feature
from dspace.dspace_objects import MetadataPatch
from dspace.dspace_objects import PatchOperation
from dspace.dspace_objects import PolicyAction
from dspace.dspace_objects import Registration
from dspace.dspace_objects import ResearcherProfile
from dspace.dspace_objects import parse_object

EPERSONS = "api/eperson/epersons"
GROUPS = "api/eperson/groups"
REGISTRATIONS = "api/eperson/registrations"
PROFILES = "api/eperson/profiles"
POLICIES = "api/authz/resourcepolicies"
AUTHORIZATIONS = "api/authz/authorizations"
FEATURES = "api/authz/features"

# Where the objects that can have permissions are
PATHS = {
    "site": "api/core/sites",
    "community": "api/core/communities",
    "collection": "api/core/collections",
    "item": "api/core/items",
    "bundle": "api/core/bundles",
    "bitstream": "api/core/bitstreams",
    "eperson": EPERSONS,
    "group": GROUPS,
}


def _object_path(obj: DSpaceObject) -> str:
    try:
        return f"{PATHS[obj.type]}/{ref_id(obj)}"
    except KeyError:
        raise ValueError(f"There are no permissions for the type {obj.type}") from None


class AccessMixin(DSpaceHttp):
    """Login, users, groups, permissions and researcher profiles."""

    # The current login

    def login_with_browser(
        self, method: str | None = None, browser: str = "chrome", timeout: float = 300, headless: bool = False
    ):
        """Log in through Shibboleth, OIDC, ORCID or SAML, in a browser window that opens for it and closes by itself.

        method is only needed when the server has more than one of them. browser is "chrome" or "msedge" to use the one
        on the computer, or "chromium", "firefox" or "webkit" after ``playwright install``. Needs
        ``pip install dspace-client[browser]``. The window starts without the user's saved logins, and this library
        never sees the password.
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

    def get_authentication_status(self) -> AuthenticationStatus:
        """Whether the client is logged in, and with which method."""
        return self._get(AuthenticationStatus, "api/authn/status")

    def get_current_user(self) -> DSpaceEPerson | None:
        """The user who is logged in, or None."""
        links = self.get_authentication_status().links or {}
        return self.get_by_link(DSpaceEPerson, links["eperson"]) if "eperson" in links else None

    def get_special_groups(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The groups that the user is in because of how or from where they logged in, and not as a member."""
        return self._get_page("api/authn/status/specialGroups", page, size)

    def create_short_lived_token(self) -> str:
        """A token that is valid for about 2 seconds.

        Add it to an address as ``?authentication-token=`` to open a restricted file where headers can't be sent, such
        as in a browser.
        """
        return self._request("POST", "api/authn/shortlivedtokens").json()["token"]

    # Users

    def get_epeople(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every user. Only administrators can list them."""
        return self._get_page(EPERSONS, page, size)

    def find_epeople(
        self, query: str, not_in_group: Ref | None = None, page: int = 0, size: int = 20
    ) -> DSpaceResponsePage:
        """Find users by name, email or uuid, optionally only the ones who are not in a group."""
        if not_in_group is None:
            return self._get_page(f"{EPERSONS}/search/byMetadata", page, size, query=query)
        group = ref_id(not_in_group)
        return self._get_page(f"{EPERSONS}/search/isNotMemberOf", page, size, query=query, group=group)

    def find_eperson_by_email(self, email: str) -> DSpaceEPerson | None:
        """The user with exactly this email, or None."""
        return self._get_optional(DSpaceEPerson, f"{EPERSONS}/search/byEmail", email=email)

    def get_eperson(self, eperson: Ref) -> DSpaceEPerson:
        """Get a user by their uuid."""
        return self._get(DSpaceEPerson, f"{EPERSONS}/{ref_id(eperson)}")

    def create_eperson(
        self,
        email: str,
        first_name: str,
        last_name: str,
        can_log_in: bool = True,
        require_certificate: bool = False,
        netid: str | None = None,
        metadata: MetadataInput | None = None,
    ) -> DSpaceEPerson:
        """Create a user. They have no password until one is set with ``change_password``.

        netid is their identifier in a login such as LDAP or Shibboleth, and metadata has other fields, such as
        eperson.phone and eperson.language.
        """
        names = {"eperson.firstname": first_name, "eperson.lastname": last_name}
        body = {
            "email": email,
            "canLogIn": can_log_in,
            "requireCertificate": require_certificate,
            "metadata": metadata_json({**(metadata or {}), **names}),
            "type": "eperson",
        }
        if netid is not None:
            body["netid"] = netid
        return self._post(DSpaceEPerson, EPERSONS, body)

    def update_eperson_metadata(self, eperson: Ref, metadata_patches: list[MetadataPatch]) -> DSpaceEPerson:
        """Change parts of the metadata of a user, such as eperson.firstname, and leave the rest as it is."""
        return self._patch(DSpaceEPerson, f"{EPERSONS}/{ref_id(eperson)}", metadata_patches)

    def set_eperson_email(self, eperson: Ref, email: str) -> DSpaceEPerson:
        """Change the email of a user, which is also what they log in with."""
        return self.__replace_in_eperson(eperson, "email", email)

    def set_eperson_netid(self, eperson: Ref, netid: str) -> DSpaceEPerson:
        """Change the netid of a user who already has one. The server refuses it for the others."""
        return self.__replace_in_eperson(eperson, "netid", netid)

    def set_eperson_can_log_in(self, eperson: Ref, can_log_in: bool) -> DSpaceEPerson:
        """Allow a user to log in, or stop them."""
        # The property is canLogIn, but the server only takes this spelling here
        return self.__replace_in_eperson(eperson, "canLogin", can_log_in)

    def set_eperson_require_certificate(self, eperson: Ref, require_certificate: bool) -> DSpaceEPerson:
        """Ask a user for a certificate to log in, or stop asking."""
        return self.__replace_in_eperson(eperson, "certificate", require_certificate)

    def __replace_in_eperson(self, eperson: Ref, name: str, value: str | bool) -> DSpaceEPerson:
        patch = MetadataPatch(op=PatchOperation.REPLACE, path=f"/{name}", value=value)
        return self._patch(DSpaceEPerson, f"{EPERSONS}/{ref_id(eperson)}", [patch])

    def change_password(
        self, eperson: Ref, new_password: str, current_password: str | None = None, token: str | None = None
    ):
        """Set the password of a user.

        current_password is required when they already have one, even for administrators. Someone who forgot it can use
        the token from the email of ``request_password_reset`` instead, without logging in.
        """
        passwords = {"new_password": new_password}
        if current_password is not None:
            passwords["current_password"] = current_password
        patch = {"op": "add", "path": "/password", "value": passwords}
        params = {"token": token} if token else None
        self._request("PATCH", f"{EPERSONS}/{ref_id(eperson)}", json=[patch], params=params)

    def delete_eperson(self, eperson: Ref):
        """Delete a user."""
        self._request("DELETE", f"{EPERSONS}/{ref_id(eperson)}")

    def get_eperson_memberships(self, eperson: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The groups that a user is a direct member of."""
        return self._get_page(f"{EPERSONS}/{ref_id(eperson)}/groups", page, size)

    # People creating their own account

    def request_registration(self, email: str, captcha: str | None = None):
        """Have the server email someone a link to create their account."""
        self.__request_registration(email, "register", captcha)

    def request_password_reset(self, email: str, captcha: str | None = None):
        """Have the server email a user a link to set a new password.

        The answer is the same when nobody has this email, so that it doesn't reveal who has an account.
        """
        self.__request_registration(email, "forgot", captcha)

    def __request_registration(self, email: str, request_type: str, captcha: str | None):
        body = {"email": email, "type": "registration"}
        # The name of the header changed between versions
        headers = {"X-Recaptcha-Token": captcha, "x-captcha-payload": captcha} if captcha else None
        self._request("POST", REGISTRATIONS, json=body, params={"accountRequestType": request_type}, headers=headers)

    def find_registration(self, token: str) -> Registration:
        """What a token from one of those emails is for. The token is in the link of the email."""
        return self._get(Registration, f"{REGISTRATIONS}/search/findByToken", token=token)

    def update_registration_email(self, registration: Registration, token: str, email: str):
        """Give the email that is missing or wrong in a registration, such as one from ORCID.

        The server sends a new token to that address, and the current one stops working.
        """
        operation = "replace" if registration.email else "add"
        patch = {"op": operation, "path": "/email", "value": [email]}
        self._request("PATCH", f"{REGISTRATIONS}/{registration.id}", json=[patch], params={"token": token})

    def create_eperson_from_registration(
        self, token: str, first_name: str, last_name: str, password: str, metadata: MetadataInput | None = None
    ) -> DSpaceEPerson:
        """Create the account of someone who registered, without logging in. The email comes with the token."""
        names = {"eperson.firstname": first_name, "eperson.lastname": last_name}
        body = {
            "canLogIn": True,
            "requireCertificate": False,
            "metadata": metadata_json({**(metadata or {}), **names}),
            "password": password,
            "type": "eperson",
        }
        return self._post(DSpaceEPerson, EPERSONS, body, token=token)

    def merge_registration(self, eperson: Ref, token: str, override: list[str] | None = None) -> DSpaceEPerson:
        """Bring what came with a registration, such as an ORCID iD, into an account that exists.

        override has the metadata fields where the registration wins over what the account has.
        """
        path = f"{EPERSONS}/{ref_id(eperson)}"
        return self._post(DSpaceEPerson, path, token=token, override=",".join(override) if override else None)

    # Groups

    def get_eperson_groups(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every group of users."""
        return self._get_page(GROUPS, page, size)

    def find_eperson_groups(
        self, query: str, not_in_group: Ref | None = None, page: int = 0, size: int = 20
    ) -> DSpaceResponsePage:
        """Find groups by name or uuid, optionally only the ones that are not in another group."""
        if not_in_group is None:
            return self._get_page(f"{GROUPS}/search/byMetadata", page, size, query=query)
        group = ref_id(not_in_group)
        return self._get_page(f"{GROUPS}/search/isNotMemberOf", page, size, query=query, group=group)

    def get_group(self, uuid: Ref) -> DSpaceEPersonGroup:
        """Get a group by its uuid."""
        return self._get(DSpaceEPersonGroup, f"{GROUPS}/{ref_id(uuid)}")

    def create_eperson_group(self, name: str, metadata: MetadataInput | None = None) -> DSpaceEPersonGroup:
        """Create a group. Two groups can't have the same name."""
        return self._post(DSpaceEPersonGroup, GROUPS, {"name": name, "metadata": metadata_json(metadata or {})})

    def rename_eperson_group(self, group: Ref, name: str) -> DSpaceEPersonGroup:
        """Change the name of a group. Groups with a role in a community or collection keep theirs."""
        patch = MetadataPatch(op=PatchOperation.REPLACE, path="/name", value=name)
        return self._patch(DSpaceEPersonGroup, f"{GROUPS}/{ref_id(group)}", [patch])

    def update_eperson_group_metadata(self, group: Ref, metadata_patches: list[MetadataPatch]) -> DSpaceEPersonGroup:
        """Change parts of the metadata of a group, such as dc.description, and leave the rest as it is."""
        return self._patch(DSpaceEPersonGroup, f"{GROUPS}/{ref_id(group)}", metadata_patches)

    def delete_eperson_group(self, group: Ref):
        """Delete a group. For the group of a role, use ``delete_group`` or ``delete_community_admin_group``."""
        self._request("DELETE", f"{GROUPS}/{ref_id(group)}")

    def get_group_members(self, group: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The users who are direct members of a group."""
        return self._get_page(f"{GROUPS}/{ref_id(group)}/epersons", page, size)

    def add_group_member(self, group: Ref, *epeople: Ref):
        """Add users to a group."""
        self._send_links("POST", f"{GROUPS}/{ref_id(group)}/epersons", *(f"{EPERSONS}/{ref_id(e)}" for e in epeople))

    def remove_group_member(self, group: Ref, eperson: Ref):
        """Take a user out of a group."""
        self._request("DELETE", f"{GROUPS}/{ref_id(group)}/epersons/{ref_id(eperson)}")

    def get_subgroups(self, group: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The groups directly in a group."""
        return self._get_page(f"{GROUPS}/{ref_id(group)}/subgroups", page, size)

    def add_subgroup(self, group_parent: Ref, group_child: Ref, timeout: int = 60) -> bool:
        """Make every member of a group a member of another one too."""
        response = self._request(
            "POST",
            f"{GROUPS}/{ref_id(group_parent)}/subgroups",
            content=self._url(f"{GROUPS}/{ref_id(group_child)}"),
            headers={"Content-Type": "text/uri-list"},
            timeout=timeout,
        )
        return response.status_code == 204

    def remove_subgroup(self, group_parent: Ref, group_child: Ref, timeout: int = 60) -> bool:
        """Take a group out of another one."""
        path = f"{GROUPS}/{ref_id(group_parent)}/subgroups/{ref_id(group_child)}"
        return self._request("DELETE", path, timeout=timeout).status_code == 204

    def get_group_object(self, group: Ref) -> DSpaceObject | None:
        """The community or collection where the group has a role, or None."""
        response = self._request("GET", f"{GROUPS}/{ref_id(group)}/object")
        return parse_object(response.json()) if response.content else None

    # The groups with a role in a community or collection

    def get_community_admin_group(self, community: Ref) -> DSpaceEPersonGroup | None:
        """The administrators of a community, or None when it has no group of its own for that."""
        return self._get_optional(DSpaceEPersonGroup, f"api/core/communities/{ref_id(community)}/adminGroup")

    def create_community_admin_group(self, community: Ref, metadata: MetadataInput | None = None) -> DSpaceEPersonGroup:
        """Create the group of administrators of a community. Add the people with ``add_group_member``."""
        body = {"metadata": metadata_json(metadata or {})}
        return self._post(DSpaceEPersonGroup, f"api/core/communities/{ref_id(community)}/adminGroup", body)

    def delete_community_admin_group(self, community: Ref):
        """Delete the group of administrators of a community, who lose the role."""
        self._request("DELETE", f"api/core/communities/{ref_id(community)}/adminGroup")

    def get_collection_role(self, collection: Ref, role_endpoint: EndpointGroup) -> DSpaceEPersonGroup | None:
        """The group that has a role in a collection, or None. For reading it can be Anonymous, which is everyone."""
        return self._get_optional(DSpaceEPersonGroup, f"api/core/collections/{ref_id(collection)}/{role_endpoint}")

    def create_collection_role(self, collection: Ref, role_endpoint: EndpointGroup) -> DSpaceEPersonGroup:
        """Create the group for a role in a collection, such as its administrators."""
        return self._post(DSpaceEPersonGroup, f"api/core/collections/{ref_id(collection)}/{role_endpoint}")

    def delete_group(self, uuid: Ref, role_endpoint: EndpointGroup, timeout: int = 60) -> bool:
        """Delete the group for a role in a collection. uuid is the one of the collection."""
        path = f"api/core/collections/{ref_id(uuid)}/{role_endpoint}"
        return self._request("DELETE", path, timeout=timeout).status_code == 204

    # Permissions

    def get_resource_policies(
        self, resource: Ref, action: PolicyAction | None = None, page: int = 0, size: int = 20
    ) -> DSpaceResponsePage:
        """The permissions of an object: who may do what with it."""
        return self._get_page(f"{POLICIES}/search/resource", page, size, uuid=ref_id(resource), action=action)

    def get_eperson_policies(
        self, eperson: Ref, resource: Ref | None = None, page: int = 0, size: int = 20
    ) -> DSpaceResponsePage:
        """The permissions given directly to a user, optionally only on one object."""
        target = None if resource is None else ref_id(resource)
        return self._get_page(f"{POLICIES}/search/eperson", page, size, uuid=ref_id(eperson), resource=target)

    def get_group_policies(
        self, group: Ref, resource: Ref | None = None, page: int = 0, size: int = 20
    ) -> DSpaceResponsePage:
        """The permissions given to a group, optionally only on one object."""
        target = None if resource is None else ref_id(resource)
        return self._get_page(f"{POLICIES}/search/group", page, size, uuid=ref_id(group), resource=target)

    def get_resource_policy(self, policy: Ref) -> DSpaceResourcePolicy:
        """Get a permission by its id."""
        return self._get(DSpaceResourcePolicy, f"{POLICIES}/{ref_id(policy)}")

    def create_resource_policy(
        self,
        resource: Ref,
        action: PolicyAction,
        eperson: Ref | None = None,
        group: Ref | None = None,
        name: str | None = None,
        description: str | None = None,
        policy_type: str | None = None,
        start_date: datetime.date | None = None,
        end_date: datetime.date | None = None,
    ) -> DSpaceResourcePolicy:
        """Let a user or a group do something with an object, optionally only between two dates.

        For an embargo, give the group Anonymous the action READ from a start date, and delete its other READ policy.
        """
        if (eperson is None) == (group is None):
            raise ValueError("Give either eperson or group")
        policy = DSpaceResourcePolicy(
            action=action,
            name=name,
            description=description,
            policyType=policy_type,
            startDate=start_date,
            endDate=end_date,
        )
        return self._post(
            DSpaceResourcePolicy,
            POLICIES,
            policy,
            resource=ref_id(resource),
            eperson=None if eperson is None else ref_id(eperson),
            group=None if group is None else ref_id(group),
        )

    def update_resource_policy(self, policy: Ref, patches: list[MetadataPatch]) -> DSpaceResourcePolicy:
        """Change a permission.

        The paths are /name, /description, /policyType, /action, /startDate and /endDate, with dates such as
        2027-12-31. Removing /startDate ends an embargo.
        """
        return self._patch(DSpaceResourcePolicy, f"{POLICIES}/{ref_id(policy)}", patches)

    def delete_resource_policy(self, policy: Ref):
        """Delete a permission."""
        self._request("DELETE", f"{POLICIES}/{ref_id(policy)}")

    def get_policy_eperson(self, policy: Ref) -> DSpaceEPerson | None:
        """The user that a permission is for, or None when it is for a group."""
        return self._get_optional(DSpaceEPerson, f"{POLICIES}/{ref_id(policy)}/eperson")

    def set_policy_eperson(self, policy: Ref, eperson: Ref):
        """Give a permission to another user. It has to be for a user already."""
        self._send_links("PUT", f"{POLICIES}/{ref_id(policy)}/eperson", f"{EPERSONS}/{ref_id(eperson)}")

    def get_policy_group(self, policy: Ref) -> DSpaceEPersonGroup | None:
        """The group that a permission is for, or None when it is for a user."""
        return self._get_optional(DSpaceEPersonGroup, f"{POLICIES}/{ref_id(policy)}/group")

    def set_policy_group(self, policy: Ref, group: Ref):
        """Give a permission to another group. It has to be for a group already."""
        self._send_links("PUT", f"{POLICIES}/{ref_id(policy)}/group", f"{GROUPS}/{ref_id(group)}")

    def get_policy_resource(self, policy: Ref) -> DSpaceObject:
        """The object that a permission is about."""
        return parse_object(self._request("GET", f"{POLICIES}/{ref_id(policy)}/resource").json())

    # What a user may do, from every permission and rule together

    def is_authorized(self, feature: str, obj: DSpaceObject | None = None) -> bool:
        """Whether the current user may do something with an object, or with the whole site when obj is None.

        For example ``client.is_authorized("withdrawItem", item)``. ``get_features`` lists the names.
        """
        obj = obj or self._get_page("api/core/sites").objects[0]
        user = self.get_current_user()
        return bool(self.get_authorizations(obj, user, feature).objects)

    def get_authorizations(
        self,
        obj: DSpaceObject,
        eperson: Ref | None = None,
        feature: str | None = None,
        page: int = 0,
        size: int = 20,
    ) -> DSpaceResponsePage:
        """What a user may do with an object, or what anyone may do without logging in when eperson is None."""
        return self._get_page(
            f"{AUTHORIZATIONS}/search/object",
            page,
            size,
            # The server only accepts the address that it calls itself by
            uri=f"{self.api_info.dspaceServer.rstrip('/')}/{_object_path(obj)}",
            eperson=None if eperson is None else ref_id(eperson),
            feature=feature,
        )

    def get_authorizations_of_objects(
        self,
        objects: list[DSpaceObject],
        eperson: Ref | None = None,
        features: list[str] | None = None,
        page: int = 0,
        size: int = 20,
    ) -> DSpaceResponsePage:
        """The same as ``get_authorizations`` for several objects of the same type at once."""
        types = {_object_path(obj).split("/", 1)[1].rpartition("/")[0].replace("/", ".") for obj in objects}
        if len(types) != 1:
            raise ValueError("Give one or more objects, all of the same type")
        return self._get_page(
            f"{AUTHORIZATIONS}/search/objects",
            page,
            size,
            uuid=[ref_id(obj) for obj in objects],
            type=types.pop(),
            eperson=None if eperson is None else ref_id(eperson),
            feature=features,
        )

    def get_authorization(self, authorization_id: str) -> Authorization:
        """Get an authorization by its id."""
        return self._get(Authorization, f"{AUTHORIZATIONS}/{ref_id(authorization_id)}")

    def get_features(self, resource_type: str | None = None, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """What can be asked in ``is_authorized``, optionally only for a type such as "core.item".

        Only administrators can list them.
        """
        path = FEATURES if resource_type is None else f"{FEATURES}/search/resourcetype"
        return self._get_page(path, page, size, type=resource_type)

    def get_feature(self, feature: str) -> Feature:
        """Get a feature by its name. Only administrators can."""
        return self._get(Feature, f"{FEATURES}/{ref_id(feature)}")

    # Researcher profiles, on servers that turn them on (``researcher-profile.entity-type``)

    def get_profile(self, eperson: Ref) -> ResearcherProfile:
        """The profile of a user."""
        return self._get(ResearcherProfile, f"{PROFILES}/{ref_id(eperson)}")

    def create_profile(self, eperson: Ref | None = None) -> ResearcherProfile:
        """Create a profile for a user, or for the current one, with a new item that describes them."""
        return self._post(ResearcherProfile, PROFILES, eperson=None if eperson is None else ref_id(eperson))

    def claim_profile(self, item: Ref, eperson: Ref | None = None) -> ResearcherProfile:
        """Make an item that already describes a person the profile of a user, or of the current one."""
        user = None if eperson is None else ref_id(eperson)
        return ResearcherProfile(
            **self._send_links("POST", PROFILES, f"api/core/items/{ref_id(item)}", eperson=user).json()
        )

    def set_profile_visible(self, eperson: Ref, visible: bool) -> ResearcherProfile:
        """Show a profile to everyone, or stop."""
        patch = MetadataPatch(op=PatchOperation.REPLACE, path="/visible", value=visible)
        return self._patch(ResearcherProfile, f"{PROFILES}/{ref_id(eperson)}", [patch])

    def get_profile_item(self, eperson: Ref) -> DSpaceItem:
        """The item that describes the user."""
        return self._get(DSpaceItem, f"{PROFILES}/{ref_id(eperson)}/item")

    def delete_profile(self, eperson: Ref):
        """Unlink a user from their profile. Depending on the server, the item is deleted too."""
        self._request("DELETE", f"{PROFILES}/{ref_id(eperson)}")
