"""What connects items: versions of the same one, and relationships between different ones."""

from enum import StrEnum
from typing import Any

from dspace._http import DSpaceHttp
from dspace._http import Ref
from dspace._http import ref_id
from dspace.dspace_objects import DSpaceItem
from dspace.dspace_objects import DSpaceResponsePage
from dspace.dspace_objects import EntityType
from dspace.dspace_objects import MetadataPatch
from dspace.dspace_objects import PatchOperation
from dspace.dspace_objects import Relationship
from dspace.dspace_objects import RelationshipType
from dspace.dspace_objects import Version
from dspace.dspace_objects import VersionHistory
from dspace.dspace_objects import WorkflowItem
from dspace.dspace_objects import WorkspaceItem

ITEMS = "api/core/items"
VERSIONS = "api/versioning/versions"
HISTORIES = "api/versioning/versionhistories"
ENTITY_TYPES = "api/core/entitytypes"
RELATIONSHIP_TYPES = "api/core/relationshiptypes"
RELATIONSHIPS = "api/core/relationships"


class CopyMetadata(StrEnum):
    """Which items keep, as their own metadata, what they had from a relationship that is deleted."""

    NONE = "none"
    ALL = "all"
    LEFT = "left"
    RIGHT = "right"
    # What the type of the relationship says
    CONFIGURED = "configured"


class RelationsMixin(DSpaceHttp):
    """Versions, entity types and relationships."""

    # Versions

    def create_version(self, item: Ref, summary: str | None = None) -> Version:
        """Start a new version of an item. It is a submission, and becomes the current version when it is archived.

        ``get_draft_version`` opens the submission.
        """
        return Version(**self._send_links("POST", VERSIONS, f"{ITEMS}/{ref_id(item)}", summary=summary).json())

    def get_item_version(self, item: Ref) -> Version | None:
        """Which version an item is, or None when it has only one."""
        return self._get_optional(Version, f"{ITEMS}/{ref_id(item)}/version")

    def get_version(self, version: Ref) -> Version:
        """Get a version by its id."""
        return self._get(Version, f"{VERSIONS}/{ref_id(version)}")

    def set_version_summary(self, version: Ref, summary: str | None) -> Version:
        """Say what is different in a version, or remove what was said."""
        current = self.get_version(version)
        # The server refuses to add what is already there, and to replace or remove what is not
        if not current.summary and not summary:
            return current
        operation = PatchOperation.REPLACE if current.summary else PatchOperation.ADD
        patch = MetadataPatch(op=operation if summary else PatchOperation.REMOVE, path="/summary", value=summary)
        return self._patch(Version, f"{VERSIONS}/{ref_id(version)}", [patch])

    def get_version_item(self, version: Ref) -> DSpaceItem:
        """The item that is this version. To delete a version, delete its item."""
        return self._get(DSpaceItem, f"{VERSIONS}/{ref_id(version)}/item")

    def get_version_history(self, version: Ref) -> VersionHistory:
        """What brings a version together with the other ones."""
        return self._get(VersionHistory, f"{VERSIONS}/{ref_id(version)}/versionhistory")

    def get_version_history_by_id(self, history: Ref) -> VersionHistory:
        """Get a history by its id."""
        return self._get(VersionHistory, f"{HISTORIES}/{ref_id(history)}")

    def get_versions(self, history: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The versions in a history, the newest first."""
        return self._get_page(f"{HISTORIES}/{ref_id(history)}/versions", page, size)

    def get_draft_version(self, history: Ref) -> WorkspaceItem | WorkflowItem | None:
        """The submission of the new version, while it is not archived, or None."""
        response = self._request("GET", f"{HISTORIES}/{ref_id(history)}/draftVersion")
        if not response.content:
            return None
        data: dict[str, Any] = response.json()
        return WorkflowItem(**data) if data["type"] == "workflowitem" else WorkspaceItem(**data)

    # Kinds of items

    def get_entity_types(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The kinds of items that can have relationships. Empty when the server doesn't use them."""
        return self._get_page(ENTITY_TYPES, page, size)

    def get_entity_type(self, label: str) -> EntityType:
        """Get a kind of item by its name, such as Publication."""
        return self._get(EntityType, f"{ENTITY_TYPES}/label/{ref_id(label)}")

    def get_entity_type_by_id(self, entity_type: Ref) -> EntityType:
        """Get a kind of item by its id."""
        return self._get(EntityType, f"{ENTITY_TYPES}/{ref_id(entity_type)}")

    def find_entity_types_to_submit(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The kinds of items that the current user can submit."""
        return self._get_page(f"{ENTITY_TYPES}/search/findAllByAuthorizedCollection", page, size)

    def find_entity_types_to_import(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The kinds of items that the current user can submit from an external source."""
        return self._get_page(f"{ENTITY_TYPES}/search/findAllByAuthorizedExternalSource", page, size)

    # Relationships

    def get_relationship_types(
        self, entity_type: str | None = None, page: int = 0, size: int = 20
    ) -> DSpaceResponsePage:
        """How items can be related, optionally only for a kind of item, such as Publication."""
        if entity_type is None:
            return self._get_page(RELATIONSHIP_TYPES, page, size)
        return self._get_page(f"{RELATIONSHIP_TYPES}/search/byEntityType", page, size, type=entity_type)

    def get_relationship_types_of(self, entity_type: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """How a kind of item can be related, by its id. ``get_relationship_types`` takes its name."""
        return self._get_page(f"{ENTITY_TYPES}/{ref_id(entity_type)}/relationshiptypes", page, size)

    def get_relationship_type(self, relationship_type: Ref) -> RelationshipType:
        """Get a type of relationship by its id."""
        return self._get(RelationshipType, f"{RELATIONSHIP_TYPES}/{ref_id(relationship_type)}")

    def get_relationships(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every relationship."""
        return self._get_page(RELATIONSHIPS, page, size)

    def get_item_relationships(
        self, item: Ref, label: str | None = None, page: int = 0, size: int = 20
    ) -> DSpaceResponsePage:
        """The relationships of an item, optionally only the ones with a name, such as isAuthorOfPublication."""
        if label is None:
            return self._get_page(f"{ITEMS}/{ref_id(item)}/relationships", page, size)
        return self._get_page(f"{RELATIONSHIPS}/search/byLabel", page, size, label=label, dso=ref_id(item))

    def find_relationships(
        self,
        relationship_type: Ref,
        label: str,
        item: Ref,
        related_items: list[Ref],
        page: int = 0,
        size: int = 20,
    ) -> DSpaceResponsePage:
        """Find which of several items are already related to another one.

        label is the name of the relationship from the side of item.
        """
        return self._get_page(
            f"{RELATIONSHIPS}/search/byItemsAndType",
            page,
            size,
            typeId=ref_id(relationship_type),
            relationshipLabel=label,
            focusItem=ref_id(item),
            relatedItem=[ref_id(related) for related in related_items],
        )

    def get_relationship(self, relationship: Ref) -> Relationship:
        """Get a relationship by its id."""
        return self._get(Relationship, f"{RELATIONSHIPS}/{ref_id(relationship)}")

    def get_type_of_relationship(self, relationship: Ref) -> RelationshipType:
        """How the items of a relationship are related."""
        return self._get(RelationshipType, f"{RELATIONSHIPS}/{ref_id(relationship)}/relationshipType")

    def create_relationship(
        self,
        relationship_type: Ref,
        left_item: Ref,
        right_item: Ref,
        leftward_value: str | None = None,
        rightward_value: str | None = None,
    ) -> Relationship:
        """Relate two items. The type says which kind is on each side.

        For the author of a publication, the publication is on the left, and rightward_value can say how the name of
        the author, on the right, is written in it. leftward_value is the opposite.
        """
        # The contract has this example with leftwardValue, but servers show the rightwardValue in the item on the left
        response = self._send_links(
            "POST",
            RELATIONSHIPS,
            f"{ITEMS}/{ref_id(left_item)}",
            f"{ITEMS}/{ref_id(right_item)}",
            relationshipType=ref_id(relationship_type),
            leftwardValue=leftward_value,
            rightwardValue=rightward_value,
        )
        return Relationship(**response.json())

    def update_relationship(self, relationship: Relationship) -> Relationship:
        """Save the places and the names of a relationship that was changed. A name that is None is removed."""
        return self._put(Relationship, f"{RELATIONSHIPS}/{ref_id(relationship)}", relationship)

    def set_relationship_left_item(self, relationship: Ref, item: Ref):
        """Change the item on the left."""
        self._send_links("PUT", f"{RELATIONSHIPS}/{ref_id(relationship)}/leftItem", f"{ITEMS}/{ref_id(item)}")

    def set_relationship_right_item(self, relationship: Ref, item: Ref):
        """Change the item on the right."""
        self._send_links("PUT", f"{RELATIONSHIPS}/{ref_id(relationship)}/rightItem", f"{ITEMS}/{ref_id(item)}")

    def delete_relationship(self, relationship: Ref, copy_metadata: CopyMetadata = CopyMetadata.NONE):
        """Delete a relationship. The items stay.

        An item shows metadata of the other one, such as the name of an author. copy_metadata says which items keep it.
        """
        params = {"copyVirtualMetadata": copy_metadata}
        self._request("DELETE", f"{RELATIONSHIPS}/{ref_id(relationship)}", params=params)
