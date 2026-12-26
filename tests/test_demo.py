"""Read-only checks against the public DSpace demo site. Run with ``pytest -m demo``."""

import pytest

from dspace import DSpaceClient

pytestmark = pytest.mark.demo


@pytest.fixture(scope="module")
def demo():
    with DSpaceClient("https://demo.dspace.org/server/") as client:
        yield client


def test_api_info(demo):
    print(demo.api_info.dspaceVersion)
    assert demo.api_info.dspaceVersion.startswith("DSpace ")


def test_communities_and_collections(demo):
    assert demo.get_communities(size=5).embedded.communities
    assert demo.get_collections(size=5).embedded.collections


def test_follows_a_link(demo):
    collection = demo.get_collections(size=1).embedded.collections[0]
    same = demo.get_by_link(type(collection), collection.links["self"])
    assert same.uuid == collection.uuid


def test_login_methods(demo):
    methods = demo.get_login_methods()
    print(methods)
    assert "password" in [m.name for m in methods]


def test_login_and_read_as_administrator():
    # The public account of the demo site. No logout here: it would end the sessions of
    # everyone else who is using the same account.
    with DSpaceClient("https://demo.dspace.org/server/") as client:
        client.login("dspacedemo+admin@gmail.com", "dspace")
        assert client.get_eperson_groups(size=5).embedded.groups
        assert client.get_epeople(size=5).embedded.epersons
        user = client.get_current_user()
        assert client.find_eperson_by_email(user.email).uuid == user.uuid
        assert client.is_authorized("administratorOf")
        community = client.get_top_communities(size=1).objects[0]
        policy = client.get_resource_policies(community).objects[0]
        assert client.get_policy_resource(policy).uuid == community.uuid


def test_search_and_browse(demo):
    results = demo.search(dso_type="item", size=5)
    print(results.page, [hit.object.handle for hit in results.hits])
    # Anyone can change the demo, so the first item may not have a handle
    item = next(hit.object for hit in results.hits if hit.object.handle)
    assert demo.get_item(item.uuid).handle == item.handle
    assert demo.find_by_identifier(item.handle).uuid == item.uuid
    assert demo.get_item_owning_collection(item).name
    assert demo.get_browse_items("title", size=5).objects
    assert demo.search_facets()


def test_goes_through_several_pages(demo):
    page = demo.get_top_communities(size=1)
    assert len(list(demo.iterate(page))) == page.page.totalElements


def test_what_anyone_may_do(demo):
    community = demo.get_top_communities(size=1).objects[0]
    assert demo.get_current_user() is None
    assert demo.is_authorized("administratorOf", community) is False


def test_versions_and_relationships(demo):
    assert demo.get_entity_types(size=5).objects
    assert demo.get_relationship_types("Publication", size=5).objects
    item = demo.search(dso_type="item", size=1).hits[0].object
    assert demo.get_item_relationships(item).page.totalElements >= 0
    version = demo.get_item_version(item)
    assert version is None or demo.get_version_item(version).uuid == item.uuid


def test_submission_settings():
    with DSpaceClient("https://demo.dspace.org/server/") as client:
        client.login("dspacedemo+admin@gmail.com", "dspace")
        collection = client.get_collections(size=1).objects[0]
        definition = client.find_submission_definition(collection)
        forms = [section.id for section in definition.sections if section.sectionType == "submission-form"]
        assert client.get_submission_form(forms[0]).fields
        assert client.find_workflow_definition(collection).name
        assert client.get_submissions(size=2).page.totalElements >= 0
        assert client.get_workflow_items(size=2).page.totalElements >= 0
        assert client.get_external_sources(size=5).objects
        assert client.get_vocabularies(size=5).objects
        assert client.get_scripts(size=5).objects
        assert client.get_processes(size=2).page.totalElements >= 0
        assert client.get_subscriptions(size=2).page.totalElements >= 0
        assert client.get_health().components
        assert client.get_correction_types().objects
        assert client.get_harvest_formats()
        assert client.get_collection_harvest(collection).harvest_type


def test_usage_and_alerts(demo):
    assert demo.get_usage_reports(demo.get_sites().objects[0]).objects
    assert demo.get_active_alerts().page.totalElements >= 0
    assert demo.get_health().status


def test_signposting(demo):
    item = demo.search(dso_type="item", size=1).objects[0].object
    assert "cite-as" in [link.rel for link in demo.get_typed_links(item)]
