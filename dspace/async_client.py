"""The client for asyncio."""

from typing import Self

from dspace._async.access import AsyncAccessMixin
from dspace._async.administration import AsyncAdministrationMixin
from dspace._async.contact import AsyncContactMixin
from dspace._async.content import AsyncContentMixin
from dspace._async.discovery import AsyncDiscoveryMixin
from dspace._async.interoperability import AsyncInteroperabilityMixin
from dspace._async.orcid import AsyncOrcidMixin
from dspace._async.quality import AsyncQualityMixin
from dspace._async.registries import AsyncRegistriesMixin
from dspace._async.relations import AsyncRelationsMixin
from dspace._async.statistics import AsyncStatisticsMixin
from dspace._async.submission import AsyncSubmissionMixin
from dspace._async.vocabularies import AsyncVocabulariesMixin
from dspace._async.workflow import AsyncWorkflowMixin


class AsyncDSpaceClient(
    AsyncContentMixin,
    AsyncDiscoveryMixin,
    AsyncRegistriesMixin,
    AsyncAccessMixin,
    AsyncSubmissionMixin,
    AsyncWorkflowMixin,
    AsyncRelationsMixin,
    AsyncVocabulariesMixin,
    AsyncAdministrationMixin,
    AsyncStatisticsMixin,
    AsyncContactMixin,
    AsyncOrcidMixin,
    AsyncQualityMixin,
    AsyncInteroperabilityMixin,
):
    """A client for asyncio, with the same methods as ``DSpaceClient``.

    The ones that ask the server for something need an ``await``, and ``iterate`` goes in an ``async for``.
    """

    def __init__(self, server: str, refresh_token_time: int = 5, timeout: float = 60):
        """Prepare a client. It connects in an ``async with`` block, or with ``connect``.

        server is the address of the REST API, such as ``https://demo.dspace.org/server/``. The login is renewed when it
        has less than refresh_token_time minutes left, and a request can take up to timeout seconds.
        """
        super().__init__(server, refresh_token_time, timeout)

    async def connect(self) -> Self:
        """Connect to the server, when there is no ``async with`` block to do it. End with ``close``.

        For example ``client = await AsyncDSpaceClient("https://demo.dspace.org/server/").connect()``.

        Raises DSpaceAddressError when there is something else at the address.
        """
        await self._connect()
        return self

    async def __aenter__(self) -> Self:
        return await self.connect()

    async def __aexit__(self, *args):
        await self.close()
