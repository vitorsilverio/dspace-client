from dspace._http import _user_agent  # noqa: F401
from dspace.content import ContentMixin
from dspace.discovery import DiscoveryMixin
from dspace.dspace_objects import DSpaceCollection
from dspace.dspace_objects import DSpaceEPersonGroup
from dspace.dspace_objects import DSpaceResponsePage
from dspace.dspace_objects import EndpointGroup
from dspace.registries import RegistriesMixin


class DSpaceClient(ContentMixin, DiscoveryMixin, RegistriesMixin):
    """A client for the REST API of a DSpace server, version 7 or later."""

    def get_eperson_groups(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every group of users."""
        return self._get_page("api/eperson/groups", page, size)

    def get_epeople(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every user. Only administrators can list them."""
        return self._get_page("api/eperson/epersons", page, size)

    def get_group(self, uuid: str) -> DSpaceEPersonGroup:
        """Get a group by its uuid."""
        return self._get(DSpaceEPersonGroup, f"api/eperson/groups/{uuid}")

    def create_collection_role(
        self, collection: DSpaceCollection | str, role_endpoint: EndpointGroup
    ) -> DSpaceEPersonGroup:
        """Create the group for a role in a collection, such as its administrators."""
        if isinstance(collection, DSpaceCollection):
            collection = collection.uuid
        return self._post(DSpaceEPersonGroup, f"api/core/collections/{collection}/{role_endpoint}")

    def delete_group(self, uuid: str, role_endpoint: EndpointGroup, timeout: int = 60):
        """Delete the group for a role in a collection. uuid is the one of the collection."""
        response = self._request("DELETE", f"api/core/collections/{uuid}/{role_endpoint}", timeout=timeout)
        return response.status_code == 204

    def add_subgroup(
        self, group_parent: DSpaceEPersonGroup | str, group_child: DSpaceEPersonGroup | str, timeout: int = 60
    ) -> bool:
        """Make every member of a group a member of another one too."""
        if isinstance(group_parent, DSpaceEPersonGroup):
            group_parent = group_parent.uuid
        if isinstance(group_child, DSpaceEPersonGroup):
            group_child = group_child.uuid
        response = self._request(
            "POST",
            f"api/eperson/groups/{group_parent}/subgroups",
            content=self._url(f"api/eperson/groups/{group_child}"),
            headers={"Content-Type": "text/uri-list"},
            timeout=timeout,
        )
        return response.status_code == 204

    def remove_subgroup(
        self, group_parent: DSpaceEPersonGroup | str, group_child: DSpaceEPersonGroup | str, timeout: int = 60
    ) -> bool:
        """Take a group out of another one."""
        if isinstance(group_parent, DSpaceEPersonGroup):
            group_parent = group_parent.uuid
        if isinstance(group_child, DSpaceEPersonGroup):
            group_child = group_child.uuid
        response = self._request(
            "DELETE", f"api/eperson/groups/{group_parent}/subgroups/{group_child}", timeout=timeout
        )
        return response.status_code == 204
