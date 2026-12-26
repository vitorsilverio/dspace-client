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
