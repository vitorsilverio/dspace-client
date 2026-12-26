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
