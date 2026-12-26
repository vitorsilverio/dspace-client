"""What only AsyncDSpaceClient has. The other tests run with it too, with ``pytest --async``."""

import ast
import asyncio
import inspect
from pathlib import Path

import make_async
import pytest
from conftest import LISTS

from dspace import AsyncDSpaceClient
from dspace import DSpaceAddressError
from dspace.dspace_client import DSpaceClient


def public(client: type) -> dict[str, object]:
    return {name: getattr(client, name) for name in dir(client) if not name.startswith("_")}


def test_has_the_same_methods():
    ordinary, asynchronous = public(DSpaceClient), public(AsyncDSpaceClient)
    assert asynchronous.keys() - ordinary.keys() == {"connect"}
    assert ordinary.keys() <= asynchronous.keys()
    for name, method in ordinary.items():
        assert inspect.signature(method).parameters == inspect.signature(asynchronous[name]).parameters


def test_is_up_to_date():
    folder = make_async.PACKAGE / "_async"
    made = make_async.make_modules()
    assert made == {path.name: path.read_text() for path in folder.glob("*.py") if path.name != "__init__.py"}


def test_everything_that_waits_is_awaited():
    # iterate waits too, but in an async for
    waits = {name for name, method in public(AsyncDSpaceClient).items() if inspect.iscoroutinefunction(method)}
    at_once = {name for name, method in public(DSpaceClient).items() if inspect.isfunction(method)} - waits
    assert at_once == {"acting_as", "get_last_execution_error", "iterate"}


def test_connecting(server):
    async def main():
        async with AsyncDSpaceClient(server.url) as client:
            assert client.api_info.dspaceName == "Fake DSpace"
        client = await AsyncDSpaceClient(server.url).connect()
        assert (await client.get_items()).page.totalElements == 1
        await client.close()
        with pytest.raises(DSpaceAddressError):
            async with AsyncDSpaceClient(server.url + "other"):
                pass

    asyncio.run(main())


def test_requests_at_the_same_time(server):
    async def as_someone(client, user, inside, outside):
        async with client.acting_as(user):
            inside.set()
            await outside.wait()
            await client.get_item(f"by-{user}")

    async def main():
        async with AsyncDSpaceClient(server.url) as client:
            await client.login("user@example.org", "secret")
            inside, outside = asyncio.Event(), asyncio.Event()
            others = [asyncio.create_task(as_someone(client, user, inside, outside)) for user in ("jane", "john")]
            await inside.wait()
            # Someone else's block doesn't change what this task does
            await client.get_item("by-me")
            outside.set()
            await asyncio.gather(*others)

    item = LISTS["/server/api/core/items"][1]
    for user in "me", "jane", "john":
        server.replies["GET", f"/server/api/core/items/by-{user}"] = item
    asyncio.run(main())
    users = {
        r["path"].split("/")[-1]: r["headers"].get("X-On-Behalf-Of") for r in server.requests if "/by-" in r["path"]
    }
    assert users == {"by-me": None, "by-jane": "jane", "by-john": "john"}


@pytest.mark.parametrize(
    "code, reason",
    [
        ("any(self._get(x) for x in y)", "can't wait inside of a GeneratorExp"),
        ("with self._stream(x) as a, b: pass", "needs a with of its own"),
        ("list(self.iterate(x))", "can only be used in a for"),
    ],
)
def test_code_that_can_not_be_made_async(tmp_path, code, reason):
    path = tmp_path / "other.py"
    path.write_text(f"class OtherMixin(DSpaceHttp):\n    def method(self):\n        {code}\n")
    trees = [ast.parse(path.read_text()), ast.parse(Path(make_async.PACKAGE / "_http.py").read_text())]
    with pytest.raises(SystemExit, match=reason):
        make_async.Writer(path, trees[0], make_async.find_methods(trees)).write()
