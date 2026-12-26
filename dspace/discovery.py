"""Finding content: browse, search and identifiers."""

from typing import Literal

from dspace._http import DSpaceHttp
from dspace._http import Ref
from dspace._http import _without_none
from dspace._http import ref_id
from dspace.dspace_objects import BrowseIndex
from dspace.dspace_objects import DSpaceObject
from dspace.dspace_objects import DSpaceResponsePage
from dspace.dspace_objects import Facet
from dspace.dspace_objects import SearchConfiguration
from dspace.dspace_objects import SearchFilter
from dspace.dspace_objects import SearchResults
from dspace.dspace_objects import parse_object

BROWSES = "api/discover/browses"
SEARCH = "api/discover/search"
FACETS = "api/discover/facets"


def _search_params(
    query: str | None,
    dso_type: str | list[str] | None,
    scope: Ref | None,
    configuration: str | None,
    filters: list[SearchFilter] | None,
) -> dict:
    params = {
        "query": query,
        "dsoType": dso_type,
        "scope": None if scope is None else ref_id(scope),
        "configuration": configuration,
    }
    for item in filters or []:
        params.setdefault(f"f.{item.name}", []).append(f"{item.value},{item.operator}")
    return params


class DiscoveryMixin(DSpaceHttp):
    # Browse

    """Browse, search and identifiers."""

    def get_browse_indexes(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The ways to browse this repository, such as title, author and dateissued."""
        return self._get_page(BROWSES, page, size)

    def get_browse_index(self, index: Ref) -> BrowseIndex:
        """Get an index by its name, such as "title"."""
        return self._get(BrowseIndex, f"{BROWSES}/{ref_id(index)}")

    def find_browse_index(self, *fields: str) -> BrowseIndex | None:
        """The index that covers a metadata field, such as dc.contributor.author."""
        return self._get_optional(BrowseIndex, f"{BROWSES}/search/byFields", fields=list(fields))

    def get_browse_entries(
        self,
        index: Ref,
        page: int = 0,
        size: int = 20,
        sort: str | None = None,
        scope: Ref | None = None,
        starts_with: str | None = None,
    ) -> DSpaceResponsePage:
        """The values of an index with entries, such as the authors, with how many items each one has.

        starts_with only gives the first page. To see the next ones, use ``iterate``.
        """
        return self._get_page(
            f"{BROWSES}/{ref_id(index)}/entries",
            page,
            size,
            sort,
            scope=None if scope is None else ref_id(scope),
            startsWith=starts_with,
        )

    def get_browse_items(
        self,
        index: Ref,
        value: str | None = None,
        authority: str | None = None,
        page: int = 0,
        size: int = 20,
        sort: str | None = None,
        scope: Ref | None = None,
        starts_with: str | None = None,
    ) -> DSpaceResponsePage:
        """The items of an index. In one with entries, value or authority says of which entry.

        starts_with only gives the first page. To see the next ones, use ``iterate``.
        """
        return self._get_page(
            f"{BROWSES}/{ref_id(index)}/items",
            page,
            size,
            sort,
            scope=None if scope is None else ref_id(scope),
            startsWith=starts_with,
            filterValue=value,
            filterAuthority=authority,
        )

    # Search

    def get_search_configuration(
        self, scope: Ref | None = None, configuration: str | None = None
    ) -> SearchConfiguration:
        """The filters and sort options that the server accepts."""
        scope_id = None if scope is None else ref_id(scope)
        return self._get(SearchConfiguration, SEARCH, scope=scope_id, configuration=configuration)

    def search(
        self,
        query: str | None = None,
        dso_type: str | list[str] | None = None,
        scope: Ref | None = None,
        filters: list[SearchFilter] | None = None,
        configuration: str | None = None,
        page: int = 0,
        size: int = 20,
        sort: str | None = None,
    ) -> SearchResults:
        """Search the repository. query can use the Solr syntax.

        The configuration "workspace" finds the submissions of the user, and "workflow" finds the reviews they can do.

        dso_type is "item", "collection" or "community", scope limits the search to a community or collection, and
        sort is a name and a direction, such as "dc.date.issued,desc".
        """
        params = _search_params(query, dso_type, scope, configuration, filters)
        return self._get(SearchResults, f"{SEARCH}/objects", page=page, size=size, sort=sort, **params)

    def search_facets(
        self,
        query: str | None = None,
        dso_type: str | list[str] | None = None,
        scope: Ref | None = None,
        filters: list[SearchFilter] | None = None,
        configuration: str | None = None,
        page: int = 0,
        size: int = 20,
    ) -> list[Facet]:
        """The facets of a search, each with its most common values."""
        params = _search_params(query, dso_type, scope, configuration, filters)
        answer = self._get(dict, f"{SEARCH}/facets", page=page, size=size, **params)
        return [Facet(**facet) for facet in answer["_embedded"]["facets"]]

    def get_facets(self, scope: Ref | None = None, configuration: str | None = None) -> list[Facet]:
        """The facets that exist, without values."""
        scope_id = None if scope is None else ref_id(scope)
        answer = self._get(dict, FACETS, scope=scope_id, configuration=configuration)
        return [Facet(**facet) for facet in answer["_embedded"]["facets"]]

    def get_facet_values(
        self,
        facet: str,
        prefix: str | None = None,
        query: str | None = None,
        dso_type: str | list[str] | None = None,
        scope: Ref | None = None,
        filters: list[SearchFilter] | None = None,
        configuration: str | None = None,
        page: int = 0,
        size: int = 20,
        sort: str | None = None,
    ) -> Facet:
        """The values of a facet, optionally only the ones that start with a prefix or match a search."""
        params = _search_params(query, dso_type, scope, configuration, filters)
        return self._get(Facet, f"{FACETS}/{ref_id(facet)}", prefix=prefix, page=page, size=size, sort=sort, **params)

    # Services for other programs

    def get_feed(
        self,
        query: str | None = None,
        scope: Ref | None = None,
        filters: list[SearchFilter] | None = None,
        configuration: str | None = None,
        page: int = 0,
        size: int = 20,
        sort: str | None = None,
        feed_format: Literal["atom", "rss"] = "atom",
    ) -> str:
        """A search as a feed in Atom or RSS, for feed readers. Only has items, the newest first unless there is a sort.

        The arguments are the ones of ``search``. filters need DSpace 9 or later: older servers ignore them.
        This is not in the REST Contract.
        """
        params = _search_params(query, None, scope, configuration, filters)
        field, _, direction = (sort or "").partition(",")
        # The server counts pages when there are filters, and items when there are not
        params |= {"start": page if filters else page * size, "rpp": size, "format": feed_format}
        params |= {"sort": field or None, "sort_direction": (direction or "asc").upper() if field else None}
        return self._request("GET", "opensearch/search", params=_without_none(params)).text

    def get_opensearch_description(self) -> str:
        """The document in XML that tells browsers and other programs how to search the repository.

        This is not in the REST Contract.
        """
        return self._request("GET", "opensearch/service").text

    def get_sitemap(self, name: str = "sitemap_index.xml") -> str:
        """A sitemap for search engines. The first one has the names of the others, such as sitemap0.xml.

        The server writes them once a day. This is not in the REST Contract.
        """
        return self._request("GET", f"sitemaps/{ref_id(name)}").text

    # Identifiers

    def find_object(self, uuid: Ref) -> DSpaceObject:
        """Find any object by its uuid, without knowing what it is. This is not in the REST Contract."""
        # The server answers with a redirect to the object
        response = self._request("GET", "api/dso/find", params={"uuid": ref_id(uuid)})
        return parse_object(self._request("GET", response.headers["Location"]).json())

    def find_by_identifier(self, identifier: str) -> DSpaceObject:
        """Find any object by its handle or DOI."""
        # The server answers with a redirect to the object
        response = self._request("GET", "api/pid/find", params={"id": identifier})
        return parse_object(self._request("GET", response.headers["Location"]).json())
