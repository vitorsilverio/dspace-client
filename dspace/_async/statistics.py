# Made from dspace/statistics.py by scripts/make_async.py. Change that file instead of this one

from dspace._async._http import AsyncDSpaceHttp
from dspace._http import Ref
from dspace._http import ref_id
from dspace.dspace_objects import CollectionReport
from dspace.dspace_objects import DSpaceObject
from dspace.dspace_objects import DSpaceResponsePage
from dspace.dspace_objects import ItemReport
from dspace.dspace_objects import ReportCondition
from dspace.dspace_objects import ReportFilter
from dspace.dspace_objects import SearchFilter
from dspace.dspace_objects import SearchResults
from dspace.dspace_objects import UsageReport
from dspace.dspace_objects import UsageReportType
from dspace.statistics import CONTENT_REPORTS
from dspace.statistics import USAGE_REPORTS


class AsyncStatisticsMixin(AsyncDSpaceHttp):
    """Statistics of use and content reports."""

    # Use

    async def get_usage_reports(self, target: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """How much something was visited, by month, country and city, and the downloads of an item.

        For the site, from ``get_sites``, it is the items that were visited most.
        """
        # The contract asks for the whole address, and the server only looks at the uuid at the end of it
        address = self._url(f"api/core/objects/{ref_id(target)}")
        return await self._get_page(f"{USAGE_REPORTS}/search/object", page, size, uri=address)

    async def get_usage_report(self, target: Ref, report_type: UsageReportType) -> UsageReport:
        """One of the reports of ``get_usage_reports``."""
        return await self._get(UsageReport, f"{USAGE_REPORTS}/{ref_id(target)}_{ref_id(report_type)}")

    async def record_view(self, target: DSpaceObject, referrer: str | None = None):
        """Count a visit to the page of something, for a program that shows it to people.

        referrer is the address of the page that they came from. DSpace counts the downloads by itself.
        """
        body = {"targetId": ref_id(target), "targetType": target.type}
        if referrer is not None:
            body["referrer"] = referrer
        await self._request("POST", "api/statistics/viewevents", json=body)

    async def record_search(
        self,
        query: str,
        results: SearchResults,
        dso_type: str | None = None,
        scope: Ref | None = None,
        filters: list[SearchFilter] | None = None,
        configuration: str | None = None,
        sort: str = "score,desc",
    ):
        """Count a search that a person made, with its results. The rest is as it was in ``search``."""
        sort_field, _, order = sort.partition(",")
        body = {
            "query": query,
            "page": results.page.model_dump(),
            "sort": {"by": sort_field, "order": order or "asc"},
            "dsoType": dso_type,
            "scope": None if scope is None else ref_id(scope),
            "configuration": configuration,
            "appliedFilters": [
                {"filter": item.name, "operator": item.operator, "value": item.value, "label": item.value}
                for item in filters or []
            ],
        }
        body = {name: value for name, value in body.items() if value is not None}
        await self._request("POST", "api/statistics/searchevents", json=body)

    # Content

    async def get_collection_report(self, filters: list[ReportFilter] | None = None) -> CollectionReport:
        """How many items of each collection match some filters, for administrators.

        Needs DSpace 8 or later with ``contentreport.enable``. It goes through every item, so it can take long.
        """
        # The server ignores the filters that it doesn't know, and then counts everything
        names = [ReportFilter(name) for name in filters or []] or None
        return await self._get(CollectionReport, f"{CONTENT_REPORTS}/filteredcollections", filters=names)

    async def get_item_report(
        self,
        conditions: list[ReportCondition] | None = None,
        filters: list[ReportFilter] | None = None,
        collections: list[Ref] | None = None,
        page: int = 0,
        size: int = 20,
    ) -> ItemReport:
        """The items that match some filters and conditions about the metadata, for administrators.

        See ``get_collection_report``.
        """
        return await self._get(
            ItemReport,
            f"{CONTENT_REPORTS}/filtereditems",
            queryPredicates=[f"{item.field}:{item.operator}:{item.value}" for item in conditions or []] or None,
            filters=[ReportFilter(name) for name in filters or []] or None,
            collections=[ref_id(collection) for collection in collections or []] or None,
            pageNumber=page,
            pageLimit=size,
        )
