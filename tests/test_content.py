"""How requests are written and answers are read. test_server.py checks the same methods on a real DSpace."""

import io
import json

import pytest
from conftest import COLLECTION
from conftest import DSO

from dspace import CollectionAction
from dspace import DSpaceApiError
from dspace import DSpaceCollection
from dspace import DSpaceItem
from dspace import DSpaceObject
from dspace import DSpaceResponsePage
from dspace import Link
from dspace import Metadata
from dspace import PoolTask
from dspace import SearchFilter
from dspace import WorkspaceItem

API = "/server/api"
ITEM = {**DSO, "inArchive": True, "discoverable": True, "withdrawn": False, "type": "item"}
BITSTREAM = {**DSO, "name": "file.txt", "sizeBytes": 4, "type": "bitstream"}


def page(name, *objects, next_link=None):
    return {
        "_embedded": {name: list(objects)},
        "_links": {"next": {"href": next_link}} if next_link else {},
        "page": {"size": 1, "totalElements": 2, "totalPages": 2, "number": 0},
    }


def test_metadata_in_every_form(server, logged_in):
    server.replies["POST", f"{API}/core/collections"] = COLLECTION
    metadata = {"dc.title": "Title", "dc.subject": ["a", Metadata(value="b", language="en")]}
    logged_in.create_collection(metadata, "c")
    assert server.last["query"] == {"parent": ["c"]}
    assert json.loads(server.last["body"]) == {
        "name": "Title",
        "metadata": {
            "dc.title": [{"value": "Title"}],
            "dc.subject": [{"value": "a"}, {"value": "b", "language": "en"}],
        },
    }


def test_replacing_metadata_keeps_the_other_properties(server, logged_in):
    path = f"{API}/core/collections/c"
    server.replies |= {("GET", path): COLLECTION, ("PUT", path): COLLECTION}
    logged_in.replace_collection_metadata("c", {"dc.title": "New"})
    sent = json.loads(server.last["body"])
    assert sent["metadata"] == {"dc.title": [{"value": "New"}]}
    assert (sent["uuid"], sent["handle"]) == (COLLECTION["uuid"], COLLECTION["handle"])
    assert "_links" not in sent


def test_asks_for_every_language_when_the_server_hides_some(server, logged_in):
    server.hides_languages = True
    logged_in.get_items(size=5)
    assert server.last["query"] == {"size": ["5"], "projection": ["allLanguages"]}
    logged_in.update_collection_metadata("c", [])
    assert server.last["query"] == {"projection": ["allLanguages"]}
    # The link to another page keeps what it has
    server.replies["GET", f"{API}/core/items"] = page("items")
    logged_in.get_by_link(DSpaceResponsePage, Link(href=f"{server.url}api/core/items?page=1&size=5"))
    assert server.last["query"] == {"page": ["1"], "size": ["5"], "projection": ["allLanguages"]}
    logged_in.get_by_link(DSpaceResponsePage, Link(href=f"{server.url}api/core/items?projection=full"))
    assert server.last["query"] == {"projection": ["full"]}
    logged_in.get_authentication_status()
    assert server.last["query"] == {}
    # It finds out only once whether the server hides them
    assert server.count("GET", f"{API}/core/sites") == 1


def test_older_servers_are_not_asked_for_every_language(server, logged_in):
    for _ in range(2):
        logged_in.get_items(size=5)
        assert server.last["query"] == {"size": ["5"]}
    assert server.count("GET", f"{API}/core/sites") == 1
    assert logged_in.get_last_execution_error() is None


@pytest.mark.parametrize("version, asks", [("DSpace 10.2", True), ("DSpace 9.1", False), ("Another one", False)])
def test_languages_when_only_the_version_is_known(server, client, version, asks):
    # Nobody can see the site without logging in, so its answer doesn't tell
    server.hides_languages = True
    client.api_info.dspaceVersion = version
    client.get_items()
    assert ("projection" in server.last["query"]) is asks


def test_replacing_metadata_keeps_the_security_level(server, logged_in):
    path = f"{API}/core/collections/c"
    values = {
        "dc.title": [{"value": "T", "language": None, "authority": None, "confidence": -1, "place": 0}],
        "dc.rights": [{"value": "R", "confidence": -1, "place": 0}],
        "dc.description": [{"value": "secret", "confidence": -1, "place": 0, "securityLevel": 2}],
    }
    server.replies["GET", path] = {**COLLECTION, "metadata": values}
    metadata = logged_in.get_collection("c").metadata
    logged_in.replace_collection_metadata("c", metadata)
    assert server.last["method"] == "GET"

    metadata["dc.description"][0].value = "new"
    logged_in.replace_collection_metadata("c", {name: metadata[name] for name in ("dc.title", "dc.description")})
    assert server.last["method"] == "PATCH"
    added = {"value": "new", "confidence": -1, "securityLevel": 2}
    assert json.loads(server.last["body"]) == [
        {"op": "remove", "path": "/metadata/dc.rights"},
        {"op": "remove", "path": "/metadata/dc.description"},
        {"op": "add", "path": "/metadata/dc.description/-", "value": added},
    ]


def test_new_items_never_show_values_with_a_security_level(server, logged_in):
    item = {**ITEM, "uuid": "i"}
    server.replies |= {("POST", f"{API}/core/items"): item, ("PATCH", f"{API}/core/items/i"): item}
    secret = Metadata(value="secret", securityLevel=2)
    logged_in.create_item({"dc.title": "T", "dc.description": [secret, "open"]}, "c")
    created, changed = server.requests[-2:]
    assert json.loads(created["body"])["metadata"] == {"dc.title": [{"value": "T"}]}
    assert json.loads(changed["body"]) == [
        {"op": "add", "path": "/metadata/dc.description/-", "value": {"value": "secret", "securityLevel": 2}},
        {"op": "add", "path": "/metadata/dc.description/-", "value": {"value": "open"}},
    ]


def test_reads_empty_metadata_values(server, logged_in):
    server.replies["GET", f"{API}/core/collections/c"] = {**COLLECTION, "metadata": {"dc.rights": [{"value": None}]}}
    assert logged_in.get_collection("c").metadata["dc.rights"][0].value is None


def test_saving_an_object_leaves_its_links_out(server, logged_in):
    path = f"{API}/core/metadataschemas/7"
    schema = {"id": 7, "prefix": "x", "namespace": "n", "type": "metadataschema", "_links": {"self": {"href": "h"}}}
    server.replies |= {("GET", path): schema, ("PUT", path): schema}
    logged_in.update_metadata_schema(logged_in.get_metadata_schema(7))
    assert json.loads(server.last["body"]) == {"id": 7, "prefix": "x", "namespace": "n", "type": "metadataschema"}


def test_related_lists_have_the_type_of_their_objects(server, logged_in):
    server.replies["GET", f"{API}/core/items/i/mappedCollections"] = page("mappedCollections", COLLECTION)
    collections = logged_in.get_item_mapped_collections("i")
    assert isinstance(collections.objects[0], DSpaceCollection)
    assert collections.embedded.collections == collections.objects


def test_iterate_asks_for_the_next_pages(server, logged_in):
    # The link has the address that the server is configured with, not the one used here
    link = "https://dspace.example.org/server/api/core/collections?page=1"
    server.replies["GET", f"{API}/core/items/i/mappedCollections"] = page("collections", COLLECTION, next_link=link)
    assert len(list(logged_in.iterate(logged_in.get_item_mapped_collections("i")))) == 2
    assert server.last["query"] == {"page": ["1"]}


def test_does_not_follow_links_to_other_sites(server, logged_in):
    before = len(server.requests)
    with pytest.raises(ValueError):
        logged_in.get_by_link(DSpaceObject, Link(href="https://example.org/something"))
    assert len(server.requests) == before


def test_first_page_is_not_sent_with_starts_with(server, logged_in):
    server.replies["GET", f"{API}/discover/browses/title/items"] = page("items", ITEM)
    logged_in.get_browse_items("title", starts_with="A")
    assert server.last["query"] == {"startsWith": ["A"], "size": ["20"]}


def test_identifiers_can_not_change_the_path(server, logged_in):
    with pytest.raises(DSpaceApiError):
        logged_in.get_item("../eperson/groups?x=1")
    assert server.last["path"] == f"{API}/core/items/..%2Feperson%2Fgroups%3Fx%3D1"


def test_object_without_an_identifier(logged_in):
    with pytest.raises(ValueError):
        logged_in.get_item(DSpaceObject(type="item"))


def test_upload(server, logged_in, tmp_path):
    server.replies["POST", f"{API}/core/bundles/b/bitstreams"] = BITSTREAM
    path = tmp_path / "açúcar.txt"
    path.write_bytes(b"text")
    logged_in.upload_bitstream("b", str(path), metadata={"dc.description": "D"})
    body = server.last["body"].decode()
    assert "text/plain" in body
    assert '{"name": "a\\u00e7\\u00facar.txt", "metadata": {"dc.description": [{"value": "D"}]}}' in body

    with pytest.raises(ValueError, match="name"):
        logged_in.upload_bitstream("b", io.BytesIO(b"text"))


@pytest.mark.parametrize(
    "server_name, local_name",
    [("file.txt", "file.txt"), ("../../file.txt", "file.txt"), ("..\\file.txt", "file.txt"), ("..", "b"), (None, "b")],
)
def test_download_stays_in_the_folder(server, logged_in, tmp_path, server_name, local_name):
    server.replies["GET", f"{API}/core/bitstreams/b"] = {**BITSTREAM, "name": server_name}
    server.replies["GET", f"{API}/core/bitstreams/b/content"] = b"text"
    assert logged_in.download_bitstream("b", tmp_path) == tmp_path / local_name
    assert (tmp_path / local_name).read_bytes() == b"text"


def test_failed_download_leaves_no_file(logged_in, tmp_path):
    with pytest.raises(DSpaceApiError, match="Not found"):
        logged_in.download_bitstream("missing", tmp_path / "file.txt")
    assert not (tmp_path / "file.txt").exists()


def test_download_tells_its_progress(server, logged_in, tmp_path):
    server.replies["GET", f"{API}/core/bitstreams/b/content"] = b"x" * 200_000
    steps = []
    logged_in.download_bitstream("b", tmp_path / "file.txt", progress=lambda done, total: steps.append((done, total)))
    assert steps[-1] == (200_000, 200_000)
    assert [done for done, _ in steps] == sorted(done for done, _ in steps)


def test_cancelled_download_keeps_the_older_file(server, logged_in, tmp_path):
    server.replies["GET", f"{API}/core/bitstreams/b/content"] = b"new"
    path = tmp_path / "file.txt"
    path.write_text("old")

    def cancel(done, total):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        logged_in.download_bitstream("b", path, progress=cancel)
    with pytest.raises(FileExistsError):
        logged_in.download_bitstream("b", path, overwrite=False)
    assert [(file.name, file.read_text()) for file in tmp_path.iterdir()] == [("file.txt", "old")]
    logged_in.download_bitstream("b", path)
    assert path.read_text() == "new"


@pytest.mark.parametrize("current, method", [(None, "POST"), (BITSTREAM, "PUT")])
def test_primary_bitstream(server, logged_in, current, method):
    path = f"{API}/core/bundles/b/primaryBitstream"
    server.replies |= {("GET", path): current, (method, path): None}
    logged_in.set_primary_bitstream("b", "f")
    assert (server.last["method"], server.last["body"].decode()) == (method, f"{server.url}api/core/bitstreams/f")


def test_item_template_of_a_collection_that_does_not_exist(server, logged_in):
    with pytest.raises(DSpaceApiError):
        logged_in.get_collection_item_template("missing")
    server.replies["GET", f"{API}/core/collections/c"] = COLLECTION
    assert logged_in.get_collection_item_template("c") is None


def test_collections_where_the_user_may_submit(server, logged_in):
    name = "findSubmitAuthorizedByCommunityAndEntityType"
    server.replies["GET", f"{API}/core/collections/search/{name}"] = page("collections", COLLECTION)
    logged_in.find_authorized_collections(CollectionAction.SUBMIT, community="c", entity_type="Person")
    assert server.last["query"] == {"uuid": ["c"], "entityType": ["Person"], "size": ["20"]}
    with pytest.raises(ValueError):
        logged_in.find_authorized_collections(CollectionAction.EDIT, community="c")


@pytest.mark.parametrize("name", ["searchResult", "searchResults"])  # the server and the contract differ
def test_search(server, logged_in, name):
    hit = {"hitHighlights": {"dc.title": ["<em>Test</em>"]}, "_embedded": {"indexableObject": ITEM}}
    server.replies["GET", f"{API}/discover/search/objects"] = {"_embedded": {name: page("objects", hit)}}
    filters = [SearchFilter(name="author", value="A"), SearchFilter(name="author", value="B", operator="contains")]
    results = logged_in.search("test", filters=filters)
    assert server.last["query"] == {
        "query": ["test"],
        "f.author": ["A,equals", "B,contains"],
        "page": ["0"],
        "size": ["20"],
    }
    assert isinstance(results.hits[0].object, DSpaceItem)
    assert results.hits[0].hitHighlights == {"dc.title": ["<em>Test</em>"]}
    assert results.page.totalElements == 2


def test_search_finds_more_than_content(server, logged_in):
    submission = {"id": 1, "type": "workspaceitem", "sections": {"page": {"dc.title": [{"value": "Draft"}]}}}
    found = [submission, {"id": 2, "type": "pooltask", "action": "reviewaction"}, {"id": 3, "type": "new kind"}]
    hits = [{"_embedded": {"indexableObject": obj}} for obj in found]
    server.replies["GET", f"{API}/discover/search/objects"] = {"_embedded": {"searchResult": page("objects", *hits)}}
    draft, task, other = [hit.object for hit in logged_in.search(configuration="workspace").hits]
    assert (type(draft), draft.metadata["dc.title"][0].value) == (WorkspaceItem, "Draft")
    assert (type(task), task.action) == (PoolTask, "reviewaction")
    assert (type(other), other.id) == (DSpaceObject, 3)


def test_search_skips_what_was_deleted(server, logged_in):
    # The search index can be late
    deleted = {"hitHighlights": None, "_embedded": {"indexableObject": None}}
    hits = page("objects", deleted, {"_embedded": {"indexableObject": ITEM}}, {"hitHighlights": None})
    server.replies["GET", f"{API}/discover/search/objects"] = {"_embedded": {"searchResult": hits}}
    assert [hit.object.id for hit in logged_in.iterate(logged_in.search())] == [ITEM["id"]]


def test_feed(server, logged_in):
    server.replies["GET", "/server/opensearch/search"] = {}
    logged_in.get_feed("light", page=2, size=10, sort="dc.title")
    assert server.last["query"] == {
        "query": ["light"],
        "start": ["20"],
        "rpp": ["10"],
        "format": ["atom"],
        "sort": ["dc.title"],
        "sort_direction": ["ASC"],
    }
    # With filters, the server wants the number of the page
    logged_in.get_feed(filters=[SearchFilter(name="author", value="A")], page=2, size=10)
    assert server.last["query"] == {"f.author": ["A,equals"], "start": ["2"], "rpp": ["10"], "format": ["atom"]}


def test_find_by_identifier(server, logged_in):
    server.replies["GET", f"{API}/core/items/i"] = ITEM
    assert isinstance(logged_in.find_by_identifier("123456789/1"), DSpaceItem)
