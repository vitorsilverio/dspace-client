# Made from dspace/content.py by scripts/make_async.py. Change that file instead of this one

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

from dspace._async._http import AsyncDSpaceHttp
from dspace._http import FileInput
from dspace._http import MetadataInput
from dspace._http import Ref
from dspace._http import T
from dspace._http import file_part
from dspace._http import metadata_json
from dspace._http import new_object_json
from dspace._http import ref_id
from dspace.content import BITSTREAMS
from dspace.content import BUNDLES
from dspace.content import COLLECTIONS
from dspace.content import COMMUNITIES
from dspace.content import ITEMS
from dspace.content import CollectionAction
from dspace.content import CommunityAction
from dspace.content import _metadata_patches
from dspace.dspace_objects import AccessStatus
from dspace.dspace_objects import DSpaceBitstream
from dspace.dspace_objects import DSpaceBitstreamFormat
from dspace.dspace_objects import DSpaceBundle
from dspace.dspace_objects import DSpaceCollection
from dspace.dspace_objects import DSpaceCommunity
from dspace.dspace_objects import DSpaceEPerson
from dspace.dspace_objects import DSpaceItem
from dspace.dspace_objects import DSpaceItemTemplate
from dspace.dspace_objects import DSpaceResponsePage
from dspace.dspace_objects import DSpaceSite
from dspace.dspace_objects import Identifier
from dspace.dspace_objects import License
from dspace.dspace_objects import MetadataPatch
from dspace.dspace_objects import PatchOperation
from dspace.exceptions import DSpaceApiError


class AsyncContentMixin(AsyncDSpaceHttp):
    # Sites

    """Sites, communities, collections, items, bundles and bitstreams."""

    async def get_sites(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The site itself, as a list with one object. Its uuid can be the scope of a search."""
        return await self._get_page("api/core/sites", page, size)

    async def update_site_metadata(self, site: Ref, metadata_patches: list[MetadataPatch]) -> DSpaceSite:
        """Change parts of the metadata of the site."""
        return await self._patch(DSpaceSite, f"api/core/sites/{ref_id(site)}", metadata_patches)

    # Communities

    async def get_communities(self, page: int = 0, size: int = 20, sort: str | None = None) -> DSpaceResponsePage:
        """Every community, at any level."""
        return await self._get_page(COMMUNITIES, page, size, sort)

    async def get_top_communities(self, page: int = 0, size: int = 20, sort: str | None = None) -> DSpaceResponsePage:
        """The communities that are not inside another one."""
        return await self._get_page(f"{COMMUNITIES}/search/top", page, size, sort)

    async def find_authorized_communities(
        self, action: CommunityAction, query: str | None = None, page: int = 0, size: int = 20
    ) -> DSpaceResponsePage:
        """The communities where the current user may do something, optionally with a text in their metadata."""
        return await self._get_page(f"{COMMUNITIES}/search/find{action}Authorized", page, size, query=query)

    async def get_community(self, community: Ref) -> DSpaceCommunity:
        """Get a community by its uuid."""
        return await self._get(DSpaceCommunity, f"{COMMUNITIES}/{ref_id(community)}")

    async def get_subcommunities(self, community: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The communities directly inside this one."""
        return await self._get_page(f"{COMMUNITIES}/{ref_id(community)}/subcommunities", page, size)

    async def get_community_collections(self, community: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The collections directly inside this community."""
        return await self._get_page(f"{COMMUNITIES}/{ref_id(community)}/collections", page, size)

    async def get_community_parent(self, community: Ref) -> DSpaceCommunity | None:
        """The community that this one is in, or None at the top."""
        return await self._get_optional(DSpaceCommunity, f"{COMMUNITIES}/{ref_id(community)}/parentCommunity")

    async def create_community(self, metadata: MetadataInput, parent: Ref | None = None) -> DSpaceCommunity:
        """Create a community, at the top or inside another one.

        For example ``await client.create_community({"dc.title": "Theses"})``.
        """
        parent_id = None if parent is None else ref_id(parent)
        return await self._post(DSpaceCommunity, COMMUNITIES, new_object_json(metadata), parent=parent_id)

    async def replace_community_metadata(self, community: Ref, metadata: MetadataInput) -> DSpaceCommunity:
        """Set the whole metadata. Fields and values that are left out are removed.

        That includes the ones that the current user can't see, so do it as an administrator. See ``Metadata`` in the
        guide.
        """
        return await self.__replace_metadata(DSpaceCommunity, COMMUNITIES, community, metadata)

    async def update_community_metadata(self, community: Ref, metadata_patches: list[MetadataPatch]) -> DSpaceCommunity:
        """Change parts of the metadata, and leave the rest as it is."""
        return await self._patch(DSpaceCommunity, f"{COMMUNITIES}/{ref_id(community)}", metadata_patches)

    async def delete_community(self, community: Ref):
        """Delete a community with everything in it."""
        await self._request("DELETE", f"{COMMUNITIES}/{ref_id(community)}")

    async def get_community_logo(self, community: Ref) -> DSpaceBitstream | None:
        """The logo, or None when there is none."""
        return await self._get_optional(DSpaceBitstream, f"{COMMUNITIES}/{ref_id(community)}/logo")

    async def set_community_logo(self, community: Ref, file: FileInput, name: str | None = None) -> DSpaceBitstream:
        """Upload a logo. If there is already one, delete it first with ``delete_bitstream``."""
        return await self.__upload(f"{COMMUNITIES}/{ref_id(community)}/logo", file, name)

    # Collections

    async def get_collections(self, page: int = 0, size: int = 20, sort: str | None = None) -> DSpaceResponsePage:
        """Every collection."""
        return await self._get_page(COLLECTIONS, page, size, sort)

    async def find_authorized_collections(
        self,
        action: CollectionAction,
        query: str | None = None,
        page: int = 0,
        size: int = 20,
        community: Ref | None = None,
        entity_type: str | None = None,
    ) -> DSpaceResponsePage:
        """The collections where the current user may do something, optionally with a text in their metadata.

        For SUBMIT they can also be limited to the ones directly in a community, or to an entity type.
        """
        if action != CollectionAction.SUBMIT and (community is not None or entity_type is not None):
            raise ValueError("community and entity_type only work with CollectionAction.SUBMIT")
        limits = ("Community" if community is not None else "", "EntityType" if entity_type is not None else "")
        by = f"By{'And'.join(filter(None, limits))}" if any(limits) else ""
        return await self._get_page(
            f"{COLLECTIONS}/search/find{action}Authorized{by}",
            page,
            size,
            query=query,
            uuid=None if community is None else ref_id(community),
            entityType=entity_type,
        )

    async def get_collection(self, collection: Ref) -> DSpaceCollection:
        """Get a collection by its uuid."""
        return await self._get(DSpaceCollection, f"{COLLECTIONS}/{ref_id(collection)}")

    async def get_collection_parent(self, collection: Ref) -> DSpaceCommunity | None:
        """The community that the collection is in."""
        return await self._get_optional(DSpaceCommunity, f"{COLLECTIONS}/{ref_id(collection)}/parentCommunity")

    async def get_collection_mapped_items(self, collection: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The items that appear in this collection but belong to another one."""
        return await self._get_page(f"{COLLECTIONS}/{ref_id(collection)}/mappedItems", page, size)

    async def get_collection_license(self, collection: Ref) -> License:
        """The license that people accept when they submit an item to this collection."""
        return await self._get(License, f"{COLLECTIONS}/{ref_id(collection)}/license")

    async def create_collection(self, metadata: MetadataInput, community: Ref) -> DSpaceCollection:
        """Create a collection in a community."""
        return await self._post(DSpaceCollection, COLLECTIONS, new_object_json(metadata), parent=ref_id(community))

    async def replace_collection_metadata(self, collection: Ref, metadata: MetadataInput) -> DSpaceCollection:
        """Set the whole metadata. Fields and values that are left out are removed.

        That includes the ones that the current user can't see, so do it as an administrator. See ``Metadata`` in the
        guide.
        """
        return await self.__replace_metadata(DSpaceCollection, COLLECTIONS, collection, metadata)

    async def update_collection_metadata(
        self, collection: Ref, metadata_patches: list[MetadataPatch]
    ) -> DSpaceCollection:
        """Change parts of the metadata, and leave the rest as it is."""
        return await self._patch(DSpaceCollection, f"{COLLECTIONS}/{ref_id(collection)}", metadata_patches)

    async def delete_collection(self, collection: Ref):
        """Delete a collection with the items that belong to it."""
        await self._request("DELETE", f"{COLLECTIONS}/{ref_id(collection)}")

    async def get_collection_logo(self, collection: Ref) -> DSpaceBitstream | None:
        """The logo, or None when there is none."""
        return await self._get_optional(DSpaceBitstream, f"{COLLECTIONS}/{ref_id(collection)}/logo")

    async def set_collection_logo(self, collection: Ref, file: FileInput, name: str | None = None) -> DSpaceBitstream:
        """Upload a logo. If there is already one, delete it first with ``delete_bitstream``."""
        return await self.__upload(f"{COLLECTIONS}/{ref_id(collection)}/logo", file, name)

    # Item templates: the metadata that every new item of a collection starts with

    async def get_collection_item_template(self, collection: Ref) -> DSpaceItemTemplate | None:
        """The template for new items, or None when the collection has none."""
        try:
            return await self._get(DSpaceItemTemplate, f"{COLLECTIONS}/{ref_id(collection)}/itemtemplate")
        except DSpaceApiError as error:
            if error.dspace_error.status != 404:
                raise
            # The same answer as for a collection that does not exist, so make sure that this one does
            await self.get_collection(collection)
            return None

    async def get_template_collection(self, item_template: Ref) -> DSpaceCollection | None:
        """The collection that a template is for, or None for an item that is not a template."""
        return await self._get_optional(DSpaceCollection, f"{ITEMS}/{ref_id(item_template)}/templateItemOf")

    async def get_item_template(self, uuid: Ref) -> DSpaceItemTemplate:
        """Get an item template by its uuid."""
        return await self._get(DSpaceItemTemplate, f"api/core/itemtemplates/{ref_id(uuid)}")

    async def create_item_template(self, collection: Ref, metadata: MetadataInput | None = None) -> DSpaceItemTemplate:
        """Create the template of a collection, which can only have one."""
        body = {"metadata": metadata_json(metadata)} if metadata else {}
        return await self._post(DSpaceItemTemplate, f"{COLLECTIONS}/{ref_id(collection)}/itemtemplate", body)

    async def update_item_template(
        self, item_template: Ref, metadata_patches: list[MetadataPatch]
    ) -> DSpaceItemTemplate:
        """Change parts of the metadata of the template, and leave the rest as it is."""
        return await self._patch(
            DSpaceItemTemplate, f"api/core/itemtemplates/{ref_id(item_template)}", metadata_patches
        )

    async def delete_item_template(self, uuid: Ref):
        """Delete a template. The items already created with it don't change."""
        await self._request("DELETE", f"api/core/itemtemplates/{ref_id(uuid)}")

    # Items

    async def get_items(self, page: int = 0, size: int = 20, sort: str | None = None) -> DSpaceResponsePage:
        """Every item, which only administrators can list. Others can use ``search`` or ``get_browse_items``."""
        return await self._get_page(ITEMS, page, size, sort)

    async def find_editable_items(self, query: str | None = None, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The items that the current user may edit, optionally with a text in their metadata."""
        return await self._get_page(f"{ITEMS}/search/findEditAuthorized", page, size, query=query)

    async def find_item_by_custom_url(self, custom_url: str) -> DSpaceItem:
        """Find an item by the custom address it was given. Needs DSpace 10 or later."""
        return await self._get(DSpaceItem, f"{ITEMS}/search/findByCustomURL", q=custom_url)

    async def get_item(self, item: Ref) -> DSpaceItem:
        """Get an item by its uuid."""
        return await self._get(DSpaceItem, f"{ITEMS}/{ref_id(item)}")

    async def create_item(self, metadata: MetadataInput, collection: Ref, discoverable: bool = True) -> DSpaceItem:
        """Create an item that is already archived, without a submission. Only administrators can do it."""
        body = new_object_json(metadata, inArchive=True, discoverable=discoverable, withdrawn=False, type="item")
        # The server would forget the security levels and show these values to everyone, so they go in afterwards
        secured = {
            name: body["metadata"].pop(name)
            for name, values in list(body["metadata"].items())
            if any("securityLevel" in value for value in values)
        }
        item = await self._post(DSpaceItem, ITEMS, body, owningCollection=ref_id(collection))
        return (
            await self._patch(DSpaceItem, f"{ITEMS}/{ref_id(item)}", _metadata_patches({}, secured))
            if secured
            else item
        )

    async def replace_item_metadata(self, item: Ref, metadata: MetadataInput) -> DSpaceItem:
        """Set the whole metadata. Fields and values that are left out are removed.

        That includes the ones that the current user can't see, so do it as an administrator. See ``Metadata`` in the
        guide.
        """
        return await self.__replace_metadata(DSpaceItem, ITEMS, item, metadata)

    async def update_item_metadata(self, item: Ref, metadata_patches: list[MetadataPatch]) -> DSpaceItem:
        """Change parts of the metadata, and leave the rest as it is."""
        return await self._patch(DSpaceItem, f"{ITEMS}/{ref_id(item)}", metadata_patches)

    async def withdraw_item(self, item: Ref) -> DSpaceItem:
        """Take an item out of the repository without deleting it."""
        return await self.__set_item_property(item, "withdrawn", True)

    async def reinstate_item(self, item: Ref) -> DSpaceItem:
        """Bring back an item that was withdrawn."""
        return await self.__set_item_property(item, "withdrawn", False)

    async def set_item_discoverable(self, item: Ref, discoverable: bool) -> DSpaceItem:
        """Show the item in searches and listings, or hide it from them."""
        return await self.__set_item_property(item, "discoverable", discoverable)

    async def __set_item_property(self, item: Ref, name: str, value: bool) -> DSpaceItem:
        patch = MetadataPatch(op=PatchOperation.REPLACE, path=f"/{name}", value=value)
        return await self._patch(DSpaceItem, f"{ITEMS}/{ref_id(item)}", [patch])

    async def delete_item(self, item: Ref, copy_virtual_metadata: str | list[str] | None = None):
        """Delete an item.

        Metadata that related items take from this one is lost, unless copy_virtual_metadata says to copy it to
        them: "all", "configured" or the ids of the relationship types.
        """
        params = {} if copy_virtual_metadata is None else {"copyVirtualMetadata": copy_virtual_metadata}
        await self._request("DELETE", f"{ITEMS}/{ref_id(item)}", params=params or None)

    async def get_item_owning_collection(self, item: Ref) -> DSpaceCollection | None:
        """The collection that the item belongs to."""
        return await self._get_optional(DSpaceCollection, f"{ITEMS}/{ref_id(item)}/owningCollection")

    async def move_item(self, item: Ref, collection: Ref, inherit_policies: bool = False):
        """Move an item to another collection, optionally taking the permissions of that collection."""
        await self._send_links(
            "PUT",
            f"{ITEMS}/{ref_id(item)}/owningCollection",
            f"{COLLECTIONS}/{ref_id(collection)}",
            inheritPolicies="true" if inherit_policies else None,
        )

    async def get_item_mapped_collections(self, item: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The other collections where the item appears."""
        return await self._get_page(f"{ITEMS}/{ref_id(item)}/mappedCollections", page, size)

    async def map_item(self, item: Ref, *collections: Ref):
        """Make the item appear in other collections too."""
        targets = [f"{COLLECTIONS}/{ref_id(collection)}" for collection in collections]
        await self._send_links("POST", f"{ITEMS}/{ref_id(item)}/mappedCollections", *targets)

    async def unmap_item(self, item: Ref, collection: Ref):
        """Stop showing the item in a collection that it was mapped to."""
        await self._request("DELETE", f"{ITEMS}/{ref_id(item)}/mappedCollections/{ref_id(collection)}")

    async def get_item_thumbnail(self, item: Ref) -> DSpaceBitstream | None:
        """The thumbnail of the main file, or None when there is none."""
        return await self._get_optional(DSpaceBitstream, f"{ITEMS}/{ref_id(item)}/thumbnail")

    async def get_item_access_status(self, item: Ref) -> AccessStatus:
        """Who can open the files of the item."""
        return await self._get(AccessStatus, f"{ITEMS}/{ref_id(item)}/accessStatus")

    async def get_item_identifiers(self, item: Ref) -> list[Identifier]:
        """The handle, DOI and other identifiers of the item."""
        answer = (await self._request("GET", f"{ITEMS}/{ref_id(item)}/identifiers")).json()
        return [Identifier(**identifier) for identifier in answer["identifiers"]]

    async def find_identifiers(self, item: Ref) -> list[Identifier]:
        """The same as ``get_item_identifiers``, from the other place where servers have them."""
        answer = (
            await self._request("GET", "api/pid/identifiers/search/findByItem", params={"uuid": ref_id(item)})
        ).json()
        return [Identifier(**identifier) for identifier in answer.get("_embedded", {}).get("identifiers", [])]

    async def get_item_submitter(self, item: Ref) -> DSpaceEPerson | None:
        """Who submitted the item, or None when the current user may not know. Needs DSpace 9 or later."""
        return await self._get_optional(DSpaceEPerson, f"{ITEMS}/{ref_id(item)}/submitter")

    async def get_iiif_manifest(self, item: Ref) -> dict[str, Any]:
        """The images of an item for viewers such as Mirador, in the format of the IIIF Presentation API 2.1.

        The server needs ``iiif.enabled``, and the item needs ``dspace.iiif.enabled`` as "true" in its metadata.
        This is not in the REST Contract.
        """
        return (await self._request("GET", f"iiif/{ref_id(item)}/manifest")).json()

    # Bundles: the groups of files of an item, such as ORIGINAL and THUMBNAIL

    async def get_item_bundles(self, item: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The bundles of an item."""
        return await self._get_page(f"{ITEMS}/{ref_id(item)}/bundles", page, size)

    async def create_bundle(
        self, item: Ref, name: str = "ORIGINAL", metadata: MetadataInput | None = None
    ) -> DSpaceBundle:
        """Create a bundle in an item, which can't have two with the same name."""
        body = {"name": name, "metadata": metadata_json(metadata or {})}
        return await self._post(DSpaceBundle, f"{ITEMS}/{ref_id(item)}/bundles", body)

    async def get_bundle(self, bundle: Ref) -> DSpaceBundle:
        """Get a bundle by its uuid."""
        return await self._get(DSpaceBundle, f"{BUNDLES}/{ref_id(bundle)}")

    async def get_bundle_item(self, bundle: Ref) -> DSpaceItem | None:
        """The item that the bundle belongs to."""
        return await self._get_optional(DSpaceItem, f"{BUNDLES}/{ref_id(bundle)}/item")

    async def delete_bundle(self, bundle: Ref):
        """Delete a bundle with the files in it."""
        await self._request("DELETE", f"{BUNDLES}/{ref_id(bundle)}")

    async def get_bundle_bitstreams(self, bundle: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The files in a bundle, in their order."""
        return await self._get_page(f"{BUNDLES}/{ref_id(bundle)}/bitstreams", page, size)

    async def reorder_bundle_bitstream(self, bundle: Ref, from_position: int, to_position: int) -> DSpaceBundle:
        """Move a file to another position in its bundle. The first position is 0."""
        patch = MetadataPatch(
            op=PatchOperation.MOVE,
            from_field=f"/_links/bitstreams/{from_position}/href",
            path=f"/_links/bitstreams/{to_position}/href",
        )
        return await self._patch(DSpaceBundle, f"{BUNDLES}/{ref_id(bundle)}", [patch])

    async def get_primary_bitstream(self, bundle: Ref) -> DSpaceBitstream | None:
        """The file that represents the bundle, if one was chosen."""
        return await self._get_optional(DSpaceBitstream, f"{BUNDLES}/{ref_id(bundle)}/primaryBitstream")

    async def set_primary_bitstream(self, bundle: Ref, bitstream: Ref):
        """Choose the file that represents the bundle, in place of the current one if there is one."""
        method = "PUT" if await self.get_primary_bitstream(bundle) else "POST"
        path = f"{BUNDLES}/{ref_id(bundle)}/primaryBitstream"
        await self._send_links(method, path, f"{BITSTREAMS}/{ref_id(bitstream)}")

    async def unset_primary_bitstream(self, bundle: Ref):
        """Leave the bundle without a primary file. The file itself stays."""
        await self._request("DELETE", f"{BUNDLES}/{ref_id(bundle)}/primaryBitstream")

    # Bitstreams: the files

    async def upload_bitstream(
        self, bundle: Ref, file: FileInput, name: str | None = None, metadata: MetadataInput | None = None
    ) -> DSpaceBitstream:
        """Upload a file to a bundle.

        The name comes from the file when there is one, so it is only required for bytes.
        """
        return await self.__upload(f"{BUNDLES}/{ref_id(bundle)}/bitstreams", file, name, metadata or {})

    async def replace_bitstream(
        self, bitstream: Ref, file: FileInput, name: str | None = None, keep_name: bool = False
    ) -> DSpaceBitstream:
        """Put a new version of a file in the place of the old one, with its metadata and permissions.

        The answer is another bitstream, with another uuid, and the old one is deleted. keep_name leaves the name as it
        was, but for the extension. Needs DSpace 10 or later, with ``replace-bitstream.enabled`` turned on.
        This is not in the REST Contract.
        """
        with file_part(file, name) as part:
            params = {"replaceName": "false" if keep_name else "true"}
            response = await self._request(
                "PUT", f"{BITSTREAMS}/{ref_id(bitstream)}/content", files={"file": part}, params=params
            )
        return DSpaceBitstream(**response.json())

    async def get_bitstream(self, bitstream: Ref) -> DSpaceBitstream:
        """Get the details of a file by its uuid. For the file itself, use ``download_bitstream``."""
        return await self._get(DSpaceBitstream, f"{BITSTREAMS}/{ref_id(bitstream)}")

    async def find_bitstream(
        self, handle: str, sequence: int | None = None, filename: str | None = None
    ) -> DSpaceBitstream | None:
        """Find a file by the handle of its item and its sequence number or name."""
        path = f"{BITSTREAMS}/search/byItemHandle"
        return await self._get_optional(DSpaceBitstream, path, handle=handle, sequence=sequence, filename=filename)

    async def get_bitstream_content(self, bitstream: Ref) -> bytes:
        """The content of a file, all in memory. For large files use ``download_bitstream``."""
        async with self._stream(f"{BITSTREAMS}/{ref_id(bitstream)}/content") as response:
            return await response.aread()

    async def download_bitstream(
        self,
        bitstream: Ref,
        destination: str | Path,
        overwrite: bool = True,
        progress: Callable[[int, int | None], object] | None = None,
    ) -> Path:
        """Save a file to a path, or with its own name in a folder that exists.

        Without overwrite, a FileExistsError is raised when there is a file there already. progress is called with how
        many bytes came so far and how many there are, or None when the server doesn't say. To cancel, raise an
        exception in it. A download that stops halfway leaves nothing behind, and an older file stays as it was.
        """
        destination = Path(destination)
        if destination.is_dir():
            # The name comes from the server: keep only its last part, so it can't leave the folder
            name = ((await self.get_bitstream(bitstream)).name or "").replace("\\", "/").rsplit("/", 1)[-1]
            destination /= name if name not in ("", ".", "..") else ref_id(bitstream)
        if not overwrite and destination.exists():
            raise FileExistsError(destination)
        async with self._stream(f"{BITSTREAMS}/{ref_id(bitstream)}/content") as response:
            length = response.headers.get("Content-Length")
            # When it comes compressed, the length is not the one of the file
            total = int(length) if length and "Content-Encoding" not in response.headers else None
            partial = destination.with_name(f".{uuid4().hex}.part")
            try:
                with partial.open("xb") as file:
                    async for chunk in response.aiter_bytes():
                        file.write(chunk)
                        if progress is not None:
                            progress(file.tell(), total)
                partial.replace(destination)
            finally:
                partial.unlink(missing_ok=True)
        return destination

    async def update_bitstream_metadata(self, bitstream: Ref, metadata_patches: list[MetadataPatch]) -> DSpaceBitstream:
        """Change parts of the metadata of a file, such as its name in dc.title."""
        return await self._patch(DSpaceBitstream, f"{BITSTREAMS}/{ref_id(bitstream)}", metadata_patches)

    async def get_bitstream_format(self, bitstream: Ref) -> DSpaceBitstreamFormat | None:
        """The format of a file, such as PDF."""
        return await self._get_optional(DSpaceBitstreamFormat, f"{BITSTREAMS}/{ref_id(bitstream)}/format")

    async def set_bitstream_format(self, bitstream: Ref, bitstream_format: Ref):
        """Correct the format of a file. ``get_bitstream_formats`` lists the ones that exist."""
        path = f"{BITSTREAMS}/{ref_id(bitstream)}/format"
        await self._send_links("PUT", path, f"api/core/bitstreamformats/{ref_id(bitstream_format)}")

    async def get_bitstream_bundle(self, bitstream: Ref) -> DSpaceBundle | None:
        """The bundle that the file is in, or None for a logo."""
        return await self._get_optional(DSpaceBundle, f"{BITSTREAMS}/{ref_id(bitstream)}/bundle")

    async def move_bitstream(self, bitstream: Ref, bundle: Ref):
        """Move a file to another bundle."""
        await self._send_links("PUT", f"{BITSTREAMS}/{ref_id(bitstream)}/bundle", f"{BUNDLES}/{ref_id(bundle)}")

    async def get_bitstream_thumbnail(self, bitstream: Ref) -> DSpaceBitstream | None:
        """The thumbnail of a file, or None when there is none."""
        return await self._get_optional(DSpaceBitstream, f"{BITSTREAMS}/{ref_id(bitstream)}/thumbnail")

    async def get_bitstream_access_status(self, bitstream: Ref) -> AccessStatus:
        """Who can open the file. Needs DSpace 9 or later."""
        return await self._get(AccessStatus, f"{BITSTREAMS}/{ref_id(bitstream)}/accessStatus")

    async def delete_bitstream(self, bitstream: Ref):
        """Delete a file, or the logo of a community or collection."""
        await self._request("DELETE", f"{BITSTREAMS}/{ref_id(bitstream)}")

    async def delete_bitstreams(self, bitstreams: list[Ref]):
        """Delete several files at once. Either all of them are deleted or none is."""
        patches = [{"op": "remove", "path": f"/bitstreams/{ref_id(bitstream)}"} for bitstream in bitstreams]
        await self._request("PATCH", BITSTREAMS, json=patches)

    async def __upload(
        self, path: str, file: FileInput, name: str | None, metadata: MetadataInput | None = None
    ) -> DSpaceBitstream:
        with file_part(file, name) as part:
            parts = {"file": part}
            if metadata is not None:
                properties = {"name": part[0], "metadata": metadata_json(metadata)}
                parts["properties"] = (None, json.dumps(properties), "application/json")
            return DSpaceBitstream(**(await self._request("POST", path, files=parts)).json())

    async def __replace_metadata(self, object_type: type[T], path: str, ref: Ref, metadata: MetadataInput) -> T:
        path = f"{path}/{ref_id(ref)}"
        current = (await self._request("GET", path)).json()
        new = metadata_json(metadata)
        if any("securityLevel" in value for values in new.values() for value in values):
            # The server only takes the security level in a PATCH. A PUT would show the values to everyone
            patches = _metadata_patches(current["metadata"], new)
            return await self._patch(object_type, path, patches) if patches else object_type(**current)
        # The server compares everything but the metadata with what it has, so start from the current object
        current.pop("_embedded", None)
        return await self._put(object_type, path, {**current, "metadata": new})
