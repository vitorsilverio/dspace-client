"""Checks that write to a real, disposable DSpace. Run with ``pytest -m server`` after starting it (see the README).

They create and delete content, so never point DSPACE_URL at a server that matters.
"""

import datetime
import io
import os
import random
import string
import time
from xml.etree import ElementTree

import pytest

from dspace import CollectionAction
from dspace import CommunityAction
from dspace import DSpaceApiError
from dspace import DSpaceAuthenticationError
from dspace import DSpaceBitstreamFormat
from dspace import DSpaceClient
from dspace import DSpaceCollection
from dspace import DSpaceCommunity
from dspace import DSpaceEPerson
from dspace import DSpaceItem
from dspace import EndpointGroup
from dspace import Feature
from dspace import Metadata
from dspace import MetadataPatch
from dspace import PatchOperation
from dspace import PolicyAction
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


def wait_for(condition, seconds=10):
    """The search index can take a moment to show what was just written."""
    for _ in range(seconds * 2):
        if result := condition():
            return result
        time.sleep(0.5)
    raise AssertionError("The search index never showed the change")


LANGUAGES = [("Light", "en"), ("Luz", "pt_BR"), ("Lumière", "fr"), ("Lux", None)]


def test_metadata_in_several_languages(client, collection, item):
    """What is read has every language, so that writing it back loses nothing."""

    def languages(obj):
        return [(value.value, value.language) for value in obj.metadata["dc.title"]]

    metadata = {**item.metadata, "dc.title": [Metadata(value=value, language=code) for value, code in LANGUAGES]}
    assert languages(client.replace_item_metadata(item, metadata)) == LANGUAGES
    read = client.get_item(item)
    assert languages(read) == LANGUAGES
    [found] = [one for one in client.iterate(client.get_items(size=100)) if one.uuid == item.uuid]
    assert languages(found) == LANGUAGES
    assert languages(client.replace_item_metadata(read, read.metadata)) == LANGUAGES
    # The places count every language
    place = languages(read).index(("Luz", "pt_BR"))
    value = Metadata(value="Claridade", language="pt_BR")
    patch = MetadataPatch(op=PatchOperation.REPLACE, path=f"/metadata/dc.title/{place}", value=value)
    changed = [LANGUAGES[0], ("Claridade", "pt_BR"), *LANGUAGES[2:]]
    assert languages(client.update_item_metadata(item, [patch])) == changed
    assert languages(client.get_item(item)) == changed


def test_metadata_that_not_everyone_sees(client, item):
    if dspace_version(client) < 10:
        pytest.skip("Values have a security level since DSpace 10")

    def seen_by(reader):
        return [value.value for value in reader.get_item(item).metadata.get("dc.description", [])]

    patches = [
        MetadataPatch(op=PatchOperation.ADD, path="/metadata/dc.description/-", value=value)
        for value in (Metadata(value="secret", securityLevel=2), Metadata(value="open"))
    ]
    client.update_item_metadata(item, patches)
    with DSpaceClient(os.environ.get("DSPACE_URL", "http://localhost:8080/server/")) as visitor:
        assert (seen_by(client), seen_by(visitor)) == (["secret", "open"], ["open"])
        value = client.get_item(item).metadata["dc.description"][0]
        value.value = "changed"
        patch = MetadataPatch(op=PatchOperation.REPLACE, path="/metadata/dc.description/0", value=value)
        client.update_item_metadata(item, [patch])
        assert (seen_by(client), seen_by(visitor)) == (["changed", "open"], ["open"])
        metadata = client.get_item(item).metadata
        metadata["dc.description"].append(Metadata(value="new"))
        client.replace_item_metadata(item, {**metadata, "dc.title": "New title"})
        assert (seen_by(client), seen_by(visitor)) == (["changed", "open", "new"], ["open", "new"])
        assert titles(client.get_item(item)) == ["New title"]

        # Every way of writing a value
        for operation, end in (("add", ""), ("add", "/0"), ("add", "/-"), ("replace", ""), ("replace", "/0")):
            value = Metadata(value=unique("secret"), securityLevel=2)
            patch = MetadataPatch(op=operation, path=f"/metadata/dc.description{end}", value=value)
            client.update_item_metadata(item, [patch])
            assert value.value in seen_by(client) and value.value not in seen_by(visitor), f"{operation} {end}"
        value = {"dc.title": "Other", "dc.description": [Metadata(value="secret", securityLevel=2), "open"]}
        item = client.create_item(value, client.get_item_owning_collection(item))
        assert (seen_by(client), seen_by(visitor)) == (["secret", "open"], ["open"])
        client.delete_item(item)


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
    change = MetadataPatch(op=PatchOperation.ADD, path="/metadata/dc.publisher", value=[{"value": "Press"}])
    client.update_item_template(template, [change])
    assert client.get_item_template(template).metadata["dc.publisher"][0].value == "Press"
    assert client.get_template_collection(template).uuid == collection.uuid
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


def test_replacing_a_file(client, bundle):
    if dspace_version(client) < 10:
        pytest.skip("Needs DSpace 10")
    first = client.upload_bitstream(bundle, b"first", name="first.txt", metadata={"dc.description": "Kept"})
    second = client.replace_bitstream(first, b"second", name="second.txt")
    assert (second.name, second.metadata["dc.description"][0].value) == ("second.txt", "Kept")
    third = client.replace_bitstream(second, b"third", name="third.md", keep_name=True)
    assert (third.name, client.get_bitstream_content(third)) == ("second.md", b"third")
    assert uuids(client.get_bundle_bitstreams(bundle)) == [third.uuid]


def test_images_for_viewers(client, item):
    with pytest.raises(DSpaceApiError, match="404"):
        client.get_iiif_manifest(item)
    patch = MetadataPatch(op=PatchOperation.ADD, path="/metadata/dspace.iiif.enabled", value=[{"value": "true"}])
    client.update_item_metadata(item, [patch])
    assert client.get_iiif_manifest(item)["label"] == item.name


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
    field = client.get_metadata_field(field)
    assert (field.element, field.prefix, field.full_name) == ("element", prefix, f"{prefix}.element.qualifier")
    field.scopeNote = "New note"
    assert client.update_metadata_field(field).scopeNote == "New note"
    assert client.get_metadata_field_schema(field).id == schema.id
    assert [f.full_name for f in client.get_metadata_fields(prefix).objects] == [field.full_name]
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


def test_feeds(client, item, collection):
    wait_for(lambda: item.name in client.get_feed(item.name))
    ATOM = "{http://www.w3.org/2005/Atom}"
    feed = ElementTree.fromstring(client.get_feed(scope=collection, sort="dc.title,asc", size=1))
    assert len(feed.findall(f"{ATOM}entry")) == 1
    title = SearchFilter(name="title", value=item.name)
    feed = ElementTree.fromstring(client.get_feed(filters=[title], feed_format="rss"))
    if dspace_version(client) >= 9:
        assert [entry.findtext("title") for entry in feed.iter("item")] == [item.name]
    assert "opensearch/search" in client.get_opensearch_description()


def test_sitemaps(client):
    def index():
        # The server writes them every minute, so there is none when it has just started
        try:
            return client.get_sitemap()
        except DSpaceApiError as error:
            assert error.dspace_error.status == 404

    assert "sitemap0.xml" in wait_for(index, seconds=70)
    assert "<urlset" in client.get_sitemap("sitemap0.xml")


def test_lists(client, item, community, collection, person, group):
    def found(obj, page):
        return obj.uuid in [other.uuid for other in client.iterate(page)]

    assert found(item, client.get_items(size=100))
    assert found(collection, client.get_collections(size=100))
    assert found(person, client.get_epeople(size=100))
    assert found(group, client.get_eperson_groups(size=100))
    assert client.get_group(group).name == group.name
    assert client.get_metadata_fields().page.totalElements > 100
    if dspace_version(client) >= 10:
        # The custom address can be the uuid too
        assert client.find_item_by_custom_url(item.uuid).uuid == item.uuid

    def may_submit(**limits):
        return found(collection, client.find_authorized_collections(CollectionAction.SUBMIT, **limits, size=100))

    # These come from the search index
    wait_for(may_submit)
    assert may_submit(community=community)
    assert not may_submit(entity_type="Publication")
    assert not may_submit(community=community, entity_type="Publication")


def test_find_by_identifier(client, item, community):
    assert isinstance(client.find_by_identifier(item.handle), DSpaceItem)
    assert isinstance(client.find_by_identifier(community.handle), DSpaceCommunity)


def test_find_by_uuid(client, item, community):
    assert isinstance(client.find_object(item.uuid), DSpaceItem)
    assert client.find_object(community.uuid).name == community.name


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


@pytest.fixture
def person(client):
    person = client.create_eperson(
        f"{unique('').strip()}@example.org", "Jane", "Doe", metadata={"eperson.language": "en"}
    )
    yield person
    client.delete_eperson(person)


@pytest.fixture
def group(client):
    group = client.create_eperson_group(unique("Group"))
    yield group
    client.delete_eperson_group(group)


def test_current_user(client):
    status = client.get_authentication_status()
    assert status.authenticated
    assert client.get_current_user().email == "admin@example.org"
    assert client.get_special_groups().objects == []
    assert client.create_short_lived_token().count(".") == 2


def test_nobody_logged_in(client, item):
    with DSpaceClient(os.environ.get("DSPACE_URL", "http://localhost:8080/server/")) as visitor:
        assert visitor.get_authentication_status().authenticated is False
        assert visitor.get_current_user() is None
        assert visitor.is_authorized("withdrawItem", item) is False


def test_users(client, person):
    assert client.get_eperson(person).metadata["eperson.language"][0].value == "en"
    assert client.find_eperson_by_email(person.email).uuid == person.uuid
    assert client.find_eperson_by_email("nobody@example.org") is None
    assert person.uuid in uuids(client.find_epeople(person.email))
    assert client.set_eperson_can_log_in(person, False).canLogIn is False
    assert client.set_eperson_can_log_in(person, True).canLogIn is True
    assert client.set_eperson_require_certificate(person, True).requireCertificate is True
    assert client.set_eperson_require_certificate(person, False).requireCertificate is False
    patch = MetadataPatch(op=PatchOperation.REPLACE, path="/metadata/eperson.firstname/0/value", value="Ann")
    assert client.update_eperson_metadata(person, [patch]).metadata["eperson.firstname"][0].value == "Ann"
    email = f"new-{person.email}"
    assert client.set_eperson_email(person, email).email == email


def test_netid(client):
    person = client.create_eperson(f"{unique('').strip()}@example.org", "Jane", "Doe", netid=unique("netid"))
    netid = unique("netid")
    assert client.set_eperson_netid(person, netid).netid == netid
    client.delete_eperson(person)


def test_passwords(client, person):
    url = os.environ.get("DSPACE_URL", "http://localhost:8080/server/")
    client.change_password(person, "First-password-1")
    client.change_password(person, "Second-password-2", current_password="First-password-1")
    with DSpaceClient(url) as other:
        with pytest.raises(DSpaceAuthenticationError):
            other.login(person.email, "First-password-1")
        other.login(person.email, "Second-password-2")
        assert other.get_current_user().uuid == person.uuid
        assert other.is_authorized("administratorOf") is False
        other.logout()
        assert other.get_current_user() is None


def test_groups(client, person, group):
    client.add_group_member(group, person, client.get_current_user())
    assert person.uuid in uuids(client.get_group_members(group))
    assert uuids(client.get_eperson_memberships(person)) == [group.uuid]
    assert client.find_epeople(person.email, not_in_group=group).objects == []
    client.remove_group_member(group, person)
    assert person.uuid not in uuids(client.get_group_members(group))
    assert uuids(client.find_epeople(person.email, not_in_group=group)) == [person.uuid]

    name = unique("Renamed")
    assert client.rename_eperson_group(group, name).name == name
    patch = MetadataPatch(op=PatchOperation.ADD, path="/metadata/dc.description", value=[Metadata(value="Text")])
    assert client.update_eperson_group_metadata(group, [patch]).metadata["dc.description"][0].value == "Text"
    assert uuids(client.find_eperson_groups(name)) == [group.uuid]

    child = client.create_eperson_group(unique("Child"))
    assert uuids(client.find_eperson_groups(child.name, not_in_group=group)) == [child.uuid]
    assert client.add_subgroup(group, child) is True
    assert uuids(client.get_subgroups(group)) == [child.uuid]
    assert client.find_eperson_groups(child.name, not_in_group=group).objects == []
    assert client.remove_subgroup(group, child) is True
    assert client.get_group_object(child) is None
    client.delete_eperson_group(child)


def test_roles(client, community, collection):
    assert client.get_community_admin_group(community) is None
    admins = client.create_community_admin_group(community, {"dc.description": "Administrators"})
    assert client.get_community_admin_group(community).uuid == admins.uuid
    assert client.get_group_object(admins).uuid == community.uuid
    client.delete_community_admin_group(community)
    assert client.get_community_admin_group(community) is None

    for role in [EndpointGroup.ADMIN, EndpointGroup.SUBMITTERS]:
        assert client.get_collection_role(collection, role) is None
        created = client.create_collection_role(collection, role)
        assert client.get_collection_role(collection, role).uuid == created.uuid
        assert client.get_group_object(created).uuid == collection.uuid
        assert client.delete_group(collection, role) is True
    for role in [EndpointGroup.ITEMREAD, EndpointGroup.BITSTREAMREAD]:
        assert client.get_collection_role(collection, role).name == "Anonymous"
    assert client.get_collection_role(collection, EndpointGroup.WORKFLOW_EDITOR) is None


def test_permissions(client, item, person, group):
    start = datetime.date(2030, 1, 31)
    policy = client.create_resource_policy(item, PolicyAction.READ, group=group, name="Embargo", start_date=start)
    assert (policy.action, policy.name, policy.startDate, policy.endDate) == ("READ", "Embargo", start, None)
    assert client.get_resource_policy(policy.id).startDate == start
    assert policy.id in [p.id for p in client.get_resource_policies(item, PolicyAction.READ).objects]
    assert client.get_resource_policies(item, PolicyAction.DELETE).objects == []
    assert [p.id for p in client.get_group_policies(group, item).objects] == [policy.id]
    assert client.get_policy_resource(policy).uuid == item.uuid
    assert client.get_policy_group(policy).uuid == group.uuid
    assert client.get_policy_eperson(policy) is None

    changes = [
        MetadataPatch(op=PatchOperation.REMOVE, path="/startDate"),
        MetadataPatch(op=PatchOperation.ADD, path="/endDate", value="2031-12-31"),
    ]
    changed = client.update_resource_policy(policy, changes)
    assert (changed.startDate, changed.endDate) == (None, datetime.date(2031, 12, 31))
    other = client.create_eperson_group(unique("Other"))
    client.set_policy_group(policy, other)
    assert client.get_policy_group(policy).uuid == other.uuid
    client.delete_resource_policy(policy)
    client.delete_eperson_group(other)

    policy = client.create_resource_policy(item, PolicyAction.WRITE, eperson=person)
    assert [p.id for p in client.get_eperson_policies(person).objects] == [policy.id]
    client.set_policy_eperson(policy, client.get_current_user())
    assert client.get_policy_eperson(policy).email == "admin@example.org"
    client.delete_resource_policy(policy)


def test_authorizations(client, item, person):
    assert client.is_authorized("administratorOf") is True
    assert client.is_authorized("withdrawItem", item) is True
    assert client.get_authorizations(item, person, "withdrawItem").objects == []

    found = client.get_authorizations(item, client.get_current_user(), "withdrawItem").objects[0]
    same = client.get_authorization(found.id)
    assert client.get_by_link(Feature, same.links["feature"]).id == "withdrawItem"
    assert client.get_by_link(DSpaceEPerson, same.links["eperson"]).email == "admin@example.org"
    assert client.get_by_link(DSpaceItem, same.links["object"]).uuid == item.uuid

    both = client.get_authorizations_of_objects([item], client.get_current_user(), ["withdrawItem", "canDelete"])
    assert len(both.objects) == 2
    assert client.get_feature("withdrawItem").resourcetypes == ["core.item"]
    for features in client.get_features("core.item"), client.get_features():
        assert "withdrawItem" in [feature.id for feature in client.iterate(features)]


def test_acting_as_another_user(client, person):
    with client.acting_as(person):
        assert client.is_authorized("administratorOf") is False
    assert client.is_authorized("administratorOf") is True


def test_researcher_profiles(client, community, person):
    # New profiles go to the first collection for people
    people = client.create_collection({"dc.title": "People", "dspace.entity.type": "Person"}, community)
    profile = client.create_profile(person)
    assert (profile.id, profile.visible) == (person.uuid, False)
    assert client.set_profile_visible(person, True).visible is True
    assert client.get_profile_eperson(person).uuid == person.uuid
    item = client.get_profile_item(person)
    assert client.get_item_owning_collection(item).uuid == people.uuid
    client.delete_profile(person)
    with pytest.raises(DSpaceApiError, match="404"):
        client.get_profile(person)

    # Someone can only claim an item with their email
    metadata = {"dc.title": "Doe, Jane", "dspace.entity.type": "Person", "person.email": person.email}
    described = client.create_item(metadata, people)
    client.claim_profile(described, person)
    assert client.get_profile_item(person).uuid == described.uuid
    client.delete_profile(person)
    client.delete_collection(people)


def test_requests_to_register(client):
    # There is no mail server here, so this only checks that the server takes the requests
    with DSpaceClient(os.environ.get("DSPACE_URL", "http://localhost:8080/server/")) as visitor:
        visitor.request_registration(f"{unique('').strip()}@example.org")
        visitor.request_password_reset("nobody@example.org")
        with pytest.raises(DSpaceApiError):
            visitor.find_registration("invalid")
