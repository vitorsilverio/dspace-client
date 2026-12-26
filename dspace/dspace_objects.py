from datetime import date
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import model_validator


class DSpaceError(BaseModel):
    timestamp: datetime
    status: int
    error: str
    message: str
    path: str


class Link(BaseModel):
    href: str


class Metadata(BaseModel):
    # Old content can have empty values
    value: str | None
    language: str | None = None
    authority: str | None = None
    confidence: int | None = None
    place: int | None = None


class PatchOperation(StrEnum):
    ADD = "add"
    MOVE = "move"
    REMOVE = "remove"
    REPLACE = "replace"


class MetadataPatch(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    op: PatchOperation
    path: str
    value: list[Metadata] | Metadata | bool | str | None = None
    from_field: str | None = Field(alias="from", default=None)


class DSpaceApiObject(BaseModel):
    dspaceUI: str
    dspaceName: str
    dspaceServer: str
    dspaceVersion: str
    type: str
    links: dict[str, Link] = Field(alias="_links")


class LoginMethod(BaseModel):
    """A way to log in that the server has enabled, such as password, ldap, shibboleth, oidc, orcid or saml."""

    name: str
    # Page to open in a browser, for the methods where another site authenticates the user
    location: str | None = None


class DSpaceObject(BaseModel):
    type: str
    id: int | str | None = None
    metadata: dict[str, list[Metadata]] | None = None
    uuid: str | None = None
    name: str | None = None
    handle: str | None = None
    links: dict[str, Link | list[Link]] | None = Field(alias="_links", default=None)


class DSpaceCommunity(DSpaceObject):
    archivedItemsCount: int


class DSpaceCollection(DSpaceObject):
    archivedItemsCount: int


class DSpaceItem(DSpaceObject):
    inArchive: bool
    discoverable: bool
    withdrawn: bool
    lastModified: datetime | None = None
    entityType: str | None = None


class DSpaceBundle(DSpaceObject):
    pass


class CheckSum(BaseModel):
    checkSumAlgorithm: str
    value: str


class DSpaceBitstream(DSpaceObject):
    sizeBytes: int | None = None
    checkSum: CheckSum | None = None
    sequenceId: int | None = None
    bundleName: str | None = None


class DSpaceSite(DSpaceObject):
    pass


class DSpaceItemTemplate(DSpaceObject):
    lastModified: datetime | None = None


class DSpaceEPersonGroup(DSpaceObject):
    permanent: bool


class DSpaceResourcePolicy(DSpaceObject):
    type: str | None = None
    policyType: str | None = None
    description: str | None = None
    action: str | None = None
    startDate: datetime | None = None
    endDate: datetime | None = None


class DSpaceEPerson(DSpaceObject):
    lastActive: datetime | None = None
    canLogIn: bool
    email: str
    requireCertificate: bool
    selfRegistered: bool | None = None
    netid: str | None = None


class SupportLevel(StrEnum):
    UNKNOWN = "UNKNOWN"
    KNOWN = "KNOWN"
    SUPPORTED = "SUPPORTED"


class DSpaceBitstreamFormat(DSpaceObject):
    type: str = "bitstreamformat"
    shortDescription: str
    description: str | None = None
    mimetype: str
    supportLevel: SupportLevel = SupportLevel.UNKNOWN
    internal: bool = False
    extensions: list[str] = []


class DSpaceMetadataSchema(DSpaceObject):
    type: str = "metadataschema"
    prefix: str
    namespace: str


class DSpaceMetadataField(DSpaceObject):
    type: str = "metadatafield"
    element: str
    qualifier: str | None = None
    scopeNote: str | None = None


class License(BaseModel):
    """The text that people accept when they submit an item to a collection."""

    # False when the collection uses the license of the whole site
    custom: bool
    text: str


class AccessStatus(BaseModel):
    """Who can open the files of an item, such as open.access, embargo, restricted or metadata.only."""

    status: str
    embargoDate: date | None = None


class Identifier(BaseModel):
    value: str
    identifierType: str | None = None
    identifierStatus: str | None = None


class SortOption(BaseModel):
    name: str
    metadata: str | None = None
    sortOrder: str | None = None


class BrowseIndex(DSpaceObject):
    """A way to browse the repository, such as by title, author or date."""

    # In a browse index this is the list of fields that it covers
    metadata: list[str] | None = None
    # valueList has entries (such as authors) that lead to items, flatBrowse goes straight to the items
    browseType: str | None = None
    dataType: str | None = None
    order: str | None = None
    sortOptions: list[SortOption] = []
    facetType: str | None = None
    vocabulary: str | None = None


class BrowseEntry(BaseModel):
    value: str
    count: int
    authority: str | None = None
    valueLang: str | None = None
    links: dict[str, Link] | None = Field(alias="_links", default=None)


class DSpaceObjectList(BaseModel):
    communities: list[DSpaceCommunity] | None = None
    collections: list[DSpaceCollection] | None = None
    items: list[DSpaceItem] | None = None
    groups: list[DSpaceEPersonGroup] | None = None
    epersons: list[DSpaceEPerson] | None = None
    bundles: list[DSpaceBundle] | None = None
    bitstreams: list[DSpaceBitstream] | None = None
    sites: list[DSpaceSite] | None = None
    resourcepolicies: list[DSpaceObject] | None = None
    bitstreamformats: list[DSpaceBitstreamFormat] | None = None
    metadataschemas: list[DSpaceMetadataSchema] | None = None
    metadatafields: list[DSpaceMetadataField] | None = None
    browses: list[BrowseIndex] | None = None
    entries: list[BrowseEntry] | None = None

    @model_validator(mode="before")
    @classmethod
    def _rename_related_lists(cls, data: Any) -> Any:
        # Lists of related objects are named after the relation, not after the type of the objects
        if isinstance(data, dict):
            names = {
                "subcommunities": "communities",
                "mappedCollections": "collections",
                "mappedItems": "items",
                "browseEntries": "entries",
            }
            return {names.get(key, key): value for key, value in data.items()}
        return data


class DSpacePageDetail(BaseModel):
    size: int
    totalElements: int
    totalPages: int
    number: int


class DSpaceResponsePage(BaseModel):
    embedded: DSpaceObjectList | None = Field(alias="_embedded", default=None)
    links: dict[str, Link] = Field(alias="_links")
    page: DSpacePageDetail

    @property
    def objects(self) -> list[Any]:
        """The objects in this page, whatever their type."""
        for _, objects in self.embedded or []:
            if objects is not None:
                return objects
        return []


# The model for each value of the type property, for answers that can be of any type
OBJECT_TYPES: dict[str, type[DSpaceObject]] = {
    "bitstream": DSpaceBitstream,
    "bundle": DSpaceBundle,
    "collection": DSpaceCollection,
    "community": DSpaceCommunity,
    "eperson": DSpaceEPerson,
    "group": DSpaceEPersonGroup,
    "item": DSpaceItem,
    "site": DSpaceSite,
}


def parse_object(data: dict[str, Any]) -> DSpaceObject:
    """Build the model that matches the type of the object, or a plain DSpaceObject for the other types."""
    return OBJECT_TYPES.get(data.get("type", ""), DSpaceObject)(**data)


class SearchFilter(BaseModel):
    """Limits a search, such as SearchFilter(name="author", value="Doe, Jane").

    ``get_search_configuration`` lists the names and operators that the server accepts.
    """

    name: str
    value: str
    operator: str = "equals"


class SearchFilterOption(BaseModel):
    """A filter that the server accepts in a search."""

    filter: str
    type: str | None = None
    hasFacets: bool = False
    openByDefault: bool = False
    operators: list[str] = []

    @model_validator(mode="before")
    @classmethod
    def _unwrap_operators(cls, data: Any) -> Any:
        if isinstance(data, dict):
            operators = [o["operator"] if isinstance(o, dict) else o for o in data.get("operators") or []]
            return {**data, "operators": operators}
        return data


class SearchConfiguration(BaseModel):
    filters: list[SearchFilterOption] = []
    sortOptions: list[SortOption] = []
    defaultSortOption: SortOption | None = None


class FacetValue(BaseModel):
    label: str
    count: int
    authorityKey: str | None = None
    links: dict[str, Link] | None = Field(alias="_links", default=None)


class Facet(BaseModel):
    """A field that search results can be narrowed by, with its values and how many results each one has."""

    name: str
    facetType: str | None = None
    facetLimit: int | None = None
    openByDefault: bool = False
    minValue: str | None = None
    maxValue: str | None = None
    values: list[FacetValue] = []
    links: dict[str, Link] | None = Field(alias="_links", default=None)

    @model_validator(mode="before")
    @classmethod
    def _unwrap_values(cls, data: Any) -> Any:
        return _lift(data, values=("_embedded", "values"))


class SearchHit(BaseModel):
    object: DSpaceObject
    # The parts of the metadata that matched, by field, with the matches between <em> and </em>
    hitHighlights: dict[str, list[str]] = {}

    @model_validator(mode="before")
    @classmethod
    def _unwrap_object(cls, data: Any) -> Any:
        data = _lift(data, object=("_embedded", "indexableObject"))
        if isinstance(data.get("object"), dict):
            data["object"] = parse_object(data["object"])
        data["hitHighlights"] = data.get("hitHighlights") or {}
        return data


class SearchResults(BaseModel):
    hits: list[SearchHit] = []
    page: DSpacePageDetail
    links: dict[str, Link] = Field(alias="_links")
    # How the results can be narrowed further
    facets: list[Facet] = []

    @model_validator(mode="before")
    @classmethod
    def _unwrap_results(cls, data: Any) -> Any:
        # The contract says searchResults, the server says searchResult
        data = _lift(data, facets=("_embedded", "facets"), searchResults=("_embedded", "searchResult"))
        results = data.pop("searchResults", None) or (data.get("_embedded") or {}).get("searchResults")
        if results:
            data |= {
                "hits": (results.get("_embedded") or {}).get("objects") or [],
                "page": results["page"],
                "_links": results["_links"],
            }
        return data

    @property
    def objects(self) -> list[SearchHit]:
        return self.hits


def _lift(data: Any, **paths: tuple[str, str]) -> Any:
    """Copy nested values to the top, because HAL keeps related data under ``_embedded``."""
    if not isinstance(data, dict):
        return data
    data = dict(data)
    for name, (outer, inner) in paths.items():
        value = (data.get(outer) or {}).get(inner)
        if value is not None:
            data[name] = value
    return data


class EndpointGroup(StrEnum):
    ADMIN = "adminGroup"
    SUBMITTERS = "submittersGroup"
    ITEMREAD = "itemReadGroup"
    BITSTREAMREAD = "bitstreamReadGroup"
    WORKFLOW_REVIEWER = "workflowGroups/reviewer"
    WORKFLOW_REVIEWMANAGERS = "workflowGroups/reviewmanagers"
    WORKFLOW_EDITOR = "workflowGroups/editor"
    WORKFLOW_FINALEDITOR = "workflowGroups/finaleditor"
