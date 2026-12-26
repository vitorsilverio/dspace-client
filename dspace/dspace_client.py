from dspace._http import _user_agent  # noqa: F401
from dspace.access import AccessMixin
from dspace.content import ContentMixin
from dspace.discovery import DiscoveryMixin
from dspace.registries import RegistriesMixin


class DSpaceClient(ContentMixin, DiscoveryMixin, RegistriesMixin, AccessMixin):
    """A client for the REST API of a DSpace server, version 7 or later."""
