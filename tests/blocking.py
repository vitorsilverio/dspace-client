"""Uses AsyncDSpaceClient as if it were DSpaceClient, so that every test can run with both of them."""

import asyncio
import contextvars
import inspect
from contextlib import contextmanager

from dspace import AsyncDSpaceClient

# One for all the clients, because a closed client can still be asked for things
RUNNER = asyncio.Runner()


class BlockingClient:
    def __init__(self, *args, **kwargs):
        # What an async with changes has to be there in the next calls too
        self._context = contextvars.copy_context()
        self._client = AsyncDSpaceClient(*args, **kwargs)
        self._run(self._client.connect())

    def _run(self, awaitable):
        async def wait():
            return await awaitable

        return RUNNER.run(wait(), context=self._context)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        self._run(self._client.close())

    def __getattr__(self, name):
        found = getattr(self._client, name)
        if not inspect.ismethod(found):
            return found

        def call(*args, **kwargs):
            result = found(*args, **kwargs)
            if inspect.isawaitable(result):
                return self._run(result)
            if hasattr(result, "__aenter__"):
                return self._block(result)
            if hasattr(result, "__anext__"):
                return self._loop(result)
            return result

        return call

    @contextmanager
    def _block(self, block):
        self._run(block.__aenter__())
        try:
            yield self
        finally:
            self._run(block.__aexit__(None, None, None))

    def _loop(self, results):
        while True:
            try:
                yield self._run(anext(results))
            except StopAsyncIteration:
                return
