from typing import Self

from dspace._http import _user_agent  # noqa: F401
from dspace.access import AccessMixin
from dspace.administration import AdministrationMixin
from dspace.contact import ContactMixin
from dspace.content import ContentMixin
from dspace.discovery import DiscoveryMixin
from dspace.interoperability import InteroperabilityMixin
from dspace.orcid import OrcidMixin
from dspace.quality import QualityMixin
from dspace.registries import RegistriesMixin
from dspace.relations import RelationsMixin
from dspace.statistics import StatisticsMixin
from dspace.submission import SubmissionMixin
from dspace.vocabularies import VocabulariesMixin
from dspace.workflow import WorkflowMixin


class DSpaceClient(
    ContentMixin,
    DiscoveryMixin,
    RegistriesMixin,
    AccessMixin,
    SubmissionMixin,
    WorkflowMixin,
    RelationsMixin,
    VocabulariesMixin,
    AdministrationMixin,
    StatisticsMixin,
    ContactMixin,
    OrcidMixin,
    QualityMixin,
    InteroperabilityMixin,
):
    """A client for the REST API of a DSpace server, version 7 or later."""

    def __init__(self, server: str, refresh_token_time: int = 5, timeout: float = 60):
        """Connect to a server.

        server is the address of the REST API, such as ``https://demo.dspace.org/server/``. The login is renewed when it
        has less than refresh_token_time minutes left, and a request can take up to timeout seconds.

        Raises DSpaceAddressError when there is something else at the address.
        """
        super().__init__(server, refresh_token_time, timeout)
        self._connect()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args):
        self.close()
