"""Checks that write to a real, disposable DSpace. Run with ``pytest -m server`` after starting it (see the README).

They create and delete content, so never point DSPACE_URL at a server that matters.
"""

import io
import os
import random
import string
import time

import pytest

from dspace import CollectionAction
from dspace import CommunityAction
from dspace import DSpaceApiError
from dspace import DSpaceBitstreamFormat
from dspace import DSpaceClient
from dspace import DSpaceCollection
from dspace import DSpaceCommunity
from dspace import DSpaceItem
from dspace import Metadata
from dspace import MetadataPatch
from dspace import PatchOperation
from dspace import SearchFilter

pytestmark = pytest.mark.server


def unique(text: str) -> str:
    # Only letters, because the search index splits words at digits
    return f"{text} {''.join(random.choices(string.ascii_lowercase, k=12))}"


@pytest.fixture(scope="module")
def client():
    with DSpaceClient(os.environ.get("DSPACE_URL", "http://localhost:8080/server/")) as client:
        print(client.api_info.dspaceVersion)
        client.login("admin@example.org", "admin")
        yield client


@pytest.fixture(scope="module")
def community(client):
    community = client.create_community({"dc.title": unique("Community")})
    yield community
    client.delete_community(community)


@pytest.fixture(scope="module")
def collection(client, community):
    return client.create_collection({"dc.title": unique("Collection")}, community)


@pytest.fixture
def item(client, collection):
    item = client.create_item(
        {"dc.title": unique("Item"), "dc.contributor.author": ["Doe, Jane", "Roe, Ann"]}, collection
    )
    yield item
    client.delete_item(item)


@pytest.fixture
def bundle(client, item):
    return client.create_bundle(item)


def dspace_version(client) -> int:
    return int(client.api_info.dspaceVersion.split()[1].split(".")[0])


def titles(obj):
    return [value.value for value in obj.metadata["dc.title"]]


def uuids(page):
    return [obj.uuid for obj in page.objects]


def wait_for(condition):
    """The search index can take a moment to show what was just written."""
    for _ in range(20):
        if result := condition():
            return result
        time.sleep(0.5)
    raise AssertionError("The search index never showed the change")


def test_communities(client, community):
    child = client.create_community({"dc.title": "Child"}, parent=community)
    assert client.get_community(child.uuid).name == "Child"
    assert uuids(client.get_subcommunities(community)) == [child.uuid]
    assert client.get_community_parent(child).uuid == community.uuid
    assert client.get_community_parent(community) is None

    top = [c.uuid for c in client.iterate(client.get_top_communities(size=1))]
    assert community.uuid in top and child.uuid not in top

    changed = client.replace_community_metadata(child, {"dc.title": "New", "dc.description": "Text"})
    assert titles(changed) == ["New"]
    patch = MetadataPatch(op=PatchOperation.REMOVE, path="/metadata/dc.description")
    assert "dc.description" not in client.update_community_metadata(child, [patch]).metadata

    client.delete_community(child)
    with pytest.raises(DSpaceApiError, match="404"):
        client.get_community(child)


def test_collections(client, community, collection):
    assert collection.uuid in uuids(client.get_community_collections(community))
    assert client.get_collection_parent(collection).uuid == community.uuid
    assert client.get_collection_license(collection).text
    assert client.get_collection(collection).name == collection.name

    other = client.create_collection({"dc.title": "Other"}, community)
    changed = client.replace_collection_metadata(other.uuid, {"dc.title": Metadata(value="New", language="en")})
    assert changed.metadata["dc.title"][0].language == "en"
    patch = MetadataPatch(op=PatchOperation.REPLACE, path="/metadata/dc.title/0", value=Metadata(value="Newer"))
    assert titles(client.update_collection_metadata(other, [patch])) == ["Newer"]
    client.delete_collection(other)


def test_item_template(client, community):
    collection = client.create_collection({"dc.title": "With a template"}, community)
    assert client.get_collection_item_template(collection) is None
    template = client.create_item_template(collection, {"dc.type": "Thesis"})
    assert client.get_collection_item_template(collection).uuid == template.uuid
    assert template.metadata["dc.type"][0].value == "Thesis"
    client.delete_item_template(template)
    assert client.get_collection_item_template(collection) is None


@pytest.mark.parametrize("kind", ["community", "collection"])
def test_logos(client, community, collection, kind):
    owner = {"community": community, "collection": collection}[kind]
    get_logo = getattr(client, f"get_{kind}_logo")
    assert get_logo(owner) is None
    logo = getattr(client, f"set_{kind}_logo")(owner, b"image", "logo.png")
    assert get_logo(owner).uuid == logo.uuid
    assert client.get_bitstream_content(logo) == b"image"
    client.delete_bitstream(logo)
    assert get_logo(owner) is None


def test_items(client, item, collection):
    found = client.get_item(item)
    assert [author.value for author in found.metadata["dc.contributor.author"]] == ["Doe, Jane", "Roe, Ann"]
    assert client.get_item_owning_collection(item).uuid == collection.uuid
    assert client.get_item_thumbnail(item) is None
    assert client.get_item_access_status(item).status == "metadata.only"
    assert any(item.handle in identifier.value for identifier in client.get_item_identifiers(item))

    assert client.set_item_discoverable(item, False).discoverable is False
    assert client.withdraw_item(item).withdrawn is True
    assert client.reinstate_item(item).withdrawn is False

    changed = client.replace_item_metadata(item, {"dc.title": "Only a title"})
    assert "dc.contributor.author" not in changed.metadata
    patch = MetadataPatch(op=PatchOperation.ADD, path="/metadata/dc.title/-", value=Metadata(value="Another"))
    assert titles(client.update_item_metadata(item, [patch])) == ["Only a title", "Another"]


def test_items_in_several_collections(client, item, community, collection):
    other = client.create_collection({"dc.title": "Other"}, community)
    client.map_item(item, other)
    assert uuids(client.get_item_mapped_collections(item)) == [other.uuid]
    assert uuids(client.get_collection_mapped_items(other)) == [item.uuid]
    client.unmap_item(item, other)
    assert client.get_item_mapped_collections(item).objects == []

    client.move_item(item, other, inherit_policies=True)
    assert client.get_item_owning_collection(item).uuid == other.uuid
    client.move_item(item, collection)
    client.delete_collection(other)


def test_files(client, bundle, item, tmp_path):
    path = tmp_path / "text.txt"
    path.write_bytes(b"from a path")
    first = client.upload_bitstream(bundle, path, metadata={"dc.description": "Açúcar"})
    second = client.upload_bitstream(bundle, io.BytesIO(b"from memory"), name="second.txt")

    assert (first.name, first.sizeBytes, first.checkSum.checkSumAlgorithm) == ("text.txt", 11, "MD5")
    assert client.get_bitstream(first).metadata["dc.description"][0].value == "Açúcar"
    assert uuids(client.get_item_bundles(item)) == [bundle.uuid]
    assert client.get_bundle(bundle).name == "ORIGINAL"
    assert client.get_bundle_item(bundle).uuid == item.uuid
    assert client.get_bitstream_bundle(first).uuid == bundle.uuid
    assert client.get_bitstream_thumbnail(first) is None

    folder = tmp_path / "downloads"
    folder.mkdir()
    assert client.download_bitstream(first, folder).read_bytes() == b"from a path"
    assert client.download_bitstream(second, folder / "other.txt").read_bytes() == b"from memory"

    assert uuids(client.get_bundle_bitstreams(bundle)) == [first.uuid, second.uuid]
    client.reorder_bundle_bitstream(bundle, 1, 0)
    assert uuids(client.get_bundle_bitstreams(bundle)) == [second.uuid, first.uuid]

    assert client.get_primary_bitstream(bundle) is None
    client.set_primary_bitstream(bundle, first)
    client.set_primary_bitstream(bundle, second)
    assert client.get_primary_bitstream(bundle).uuid == second.uuid
    client.unset_primary_bitstream(bundle)
    assert client.get_primary_bitstream(bundle) is None

    assert client.find_bitstream(item.handle, filename="second.txt").uuid == second.uuid
    patch = MetadataPatch(op=PatchOperation.REPLACE, path="/metadata/dc.title/0/value", value="renamed.txt")
    assert client.update_bitstream_metadata(second, [patch]).name == "renamed.txt"

    pdf = next(f for f in client.iterate(client.get_bitstream_formats()) if f.mimetype == "application/pdf")
    client.set_bitstream_format(first, pdf)
    assert client.get_bitstream_format(first).mimetype == "application/pdf"

    other = client.create_bundle(item, "OTHER")
    client.move_bitstream(first, other)
    assert uuids(client.get_bundle_bitstreams(other)) == [first.uuid]

    client.delete_bitstreams([first, second])
    assert client.get_bundle_bitstreams(other).objects == []
    client.delete_bundle(other)


def test_added_in_dspace_9(client, item, bundle):
    if dspace_version(client) < 9:
        pytest.skip("Added in DSpace 9")
    assert client.get_item_submitter(item).email == "admin@example.org"
    file = client.upload_bitstream(bundle, b"text", "file.txt")
    assert client.get_bitstream_access_status(file).status == "open.access"


def test_bitstream_formats(client):
    created = client.create_bitstream_format(
        DSpaceBitstreamFormat(shortDescription=unique("Test"), mimetype="application/x-test", extensions=["tst"])
    )
    created.description = "Changed"
    assert client.update_bitstream_format(created).description == "Changed"
    assert client.get_bitstream_format_by_id(created).extensions == ["tst"]
    client.delete_bitstream_format(created)


def test_metadata_registry(client):
    prefix = unique("").strip()
    schema = client.create_metadata_schema(prefix, f"http://example.org/{prefix}")
    schema.namespace += "/new"
    assert client.update_metadata_schema(schema).namespace.endswith("/new")
    assert client.get_metadata_schema(schema.id).prefix == prefix
    assert prefix in [s.prefix for s in client.iterate(client.get_metadata_schemas())]

    field = client.create_metadata_field(schema, "element", "qualifier", "Note")
    field.scopeNote = "New note"
    assert client.update_metadata_field(field).scopeNote == "New note"
    assert client.get_metadata_field(field).element == "element"
    assert client.get_metadata_field_schema(field).id == schema.id
    assert [f.id for f in client.get_metadata_fields(prefix).objects] == [field.id]
    wait_for(lambda: client.find_metadata_fields(exact_name=f"{prefix}.element.qualifier").objects)
    client.delete_metadata_field(field)
    client.delete_metadata_schema(schema)


def test_browse(client, item, community):
    assert {"title", "author"} <= {index.id for index in client.get_browse_indexes().objects}
    assert client.get_browse_index("title").browseType == "flatBrowse"
    assert client.find_browse_index("dc.contributor.author").id == "author"
    assert client.find_browse_index("dc.rights") is None

    entries = wait_for(lambda: client.get_browse_entries("author", scope=community, starts_with="Doe").objects)
    assert (entries[0].value, entries[0].count) == ("Doe, Jane", 1)
    assert uuids(client.get_browse_items("author", value="Doe, Jane", scope=community)) == [item.uuid]
    assert item.uuid in uuids(client.get_browse_items("title", scope=community, sort="title,desc"))


def test_search(client, item, community, collection):
    author = SearchFilter(name="author", value="Doe, Jane")
    results = wait_for(lambda: client.search(scope=community, dso_type="item", filters=[author]).hits)
    assert isinstance(results[0].object, DSpaceItem)
    assert results[0].object.uuid == item.uuid
    assert client.search(scope=community, filters=[SearchFilter(name="author", value="Nobody")]).hits == []

    everything = client.search(scope=community, dso_type=["item", "collection"], size=1)
    types = {type(hit.object) for hit in client.iterate(everything)}
    assert {DSpaceItem, DSpaceCollection} <= types

    word = item.name.split()[-1]
    assert [hit.object.uuid for hit in client.search(word).hits] == [item.uuid]

    configuration = client.get_search_configuration()
    assert "contains" in next(f for f in configuration.filters if f.filter == "title").operators

    assert "author" in [facet.name for facet in client.get_facets()]
    facet = next(facet for facet in client.search_facets(scope=community) if facet.name == "author")
    assert {"Doe, Jane", "Roe, Ann"} <= {value.label for value in facet.values}
    assert [v.label for v in client.get_facet_values("author", prefix="roe", scope=community).values] == ["Roe, Ann"]


def test_find_by_identifier(client, item, community):
    assert isinstance(client.find_by_identifier(item.handle), DSpaceItem)
    assert isinstance(client.find_by_identifier(community.handle), DSpaceCommunity)


def test_what_the_user_may_do(client, item, community, collection):
    if dspace_version(client) >= 10:
        for action in CommunityAction:
            assert client.find_authorized_communities(action, query=community.name).page.totalElements >= 1
        assert client.find_authorized_collections(CollectionAction.EDIT, query=collection.name).objects
    assert client.find_authorized_collections(CollectionAction.ADMIN, query=collection.name).objects
    submit = wait_for(
        lambda: client.find_authorized_collections(CollectionAction.SUBMIT, community=community, size=100).objects
    )
    assert collection.uuid in [c.uuid for c in submit]
    assert client.find_editable_items(query=item.name).page.totalElements >= 0


def test_site(client):
    site = client.get_sites().objects[0]
    patch = MetadataPatch(op=PatchOperation.ADD, path="/metadata/dc.description", value=[Metadata(value="Test")])
    assert client.update_site_metadata(site, [patch]).metadata["dc.description"][0].value == "Test"
