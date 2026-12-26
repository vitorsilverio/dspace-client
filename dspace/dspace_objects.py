from datetime import date
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import model_validator


class DSpaceError(BaseModel):
    """The details of an error, as the server describes it."""

    timestamp: datetime
    status: int
    error: str
    message: str
    path: str


class Link(BaseModel):
    """The address of a related object. ``DSpaceClient.get_by_link`` opens it."""

    href: str


class Metadata(BaseModel):
    """One value of a metadata field."""

    # Old content can have empty values
    value: str | None
    language: str | None = None
    authority: str | None = None
    confidence: int | None = None
    place: int | None = None


class PatchOperation(StrEnum):
    """What a MetadataPatch does."""

    ADD = "add"
    MOVE = "move"
    REMOVE = "remove"
    REPLACE = "replace"


class MetadataPatch(BaseModel):
    """A change to part of the metadata.

    The path is ``/metadata/dc.title`` for all the values of a field, ``/metadata/dc.title/0`` for the first one, and
    ``/metadata/dc.title/-`` to add one at the end.
    """

    model_config = ConfigDict(populate_by_name=True)

    op: PatchOperation
    path: str
    value: list[Metadata] | Metadata | bool | str | dict[str, Any] | list[dict[str, Any]] | None = None
    from_field: str | None = Field(alias="from", default=None)


class DSpaceApiObject(BaseModel):
    """What the server says about itself, such as its name and version."""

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
    """What every object has. The other models add the properties of their type."""

    type: str
    id: int | str | None = None
    metadata: dict[str, list[Metadata]] | None = None
    uuid: str | None = None
    name: str | None = None
    handle: str | None = None
    links: dict[str, Link | list[Link]] | None = Field(alias="_links", default=None)


class DSpaceCommunity(DSpaceObject):
    """A group of collections and of other communities."""

    archivedItemsCount: int


class DSpaceCollection(DSpaceObject):
    """A group of items."""

    archivedItemsCount: int


class DSpaceItem(DSpaceObject):
    """A work in the repository, with its metadata. Its files are in bundles."""

    inArchive: bool
    discoverable: bool
    withdrawn: bool
    lastModified: datetime | None = None
    entityType: str | None = None


class DSpaceBundle(DSpaceObject):
    """A group of files of an item. ORIGINAL has the ones that people upload."""


class CheckSum(BaseModel):
    """The checksum that the server calculated for a file."""

    checkSumAlgorithm: str
    value: str


class DSpaceBitstream(DSpaceObject):
    """A file, with its details but not its content."""

    sizeBytes: int | None = None
    checkSum: CheckSum | None = None
    sequenceId: int | None = None
    bundleName: str | None = None


class DSpaceSite(DSpaceObject):
    """The repository as a whole."""


class DSpaceItemTemplate(DSpaceObject):
    """The metadata that every new item of a collection starts with."""

    lastModified: datetime | None = None


class DSpaceEPersonGroup(DSpaceObject):
    """A group of users."""

    permanent: bool


class PolicyAction(StrEnum):
    """What a resource policy lets people do."""

    READ = "READ"
    WRITE = "WRITE"
    ADD = "ADD"
    REMOVE = "REMOVE"
    DELETE = "DELETE"
    ADMIN = "ADMIN"
    WITHDRAWN_READ = "WITHDRAWN_READ"
    # In a collection: who can read the files and the items that are added to it from now on
    DEFAULT_BITSTREAM_READ = "DEFAULT_BITSTREAM_READ"
    DEFAULT_ITEM_READ = "DEFAULT_ITEM_READ"


class DSpaceResourcePolicy(DSpaceObject):
    """A permission: who may do an action, and when."""

    type: str = "resourcepolicy"
    policyType: str | None = None
    description: str | None = None
    action: str | None = None
    # The first and the last day when it is valid. Without them, it always is
    startDate: date | None = None
    endDate: date | None = None


class Feature(BaseModel):
    """Something that a user may be allowed to do, such as withdrawItem or administratorOf."""

    id: str
    description: str | None = None
    # The types of object that it is about, such as core.item
    resourcetypes: list[str] = []


class Authorization(BaseModel):
    """That a user may do something with an object. The links lead to the user, the feature and the object."""

    id: str
    links: dict[str, Link] | None = Field(alias="_links", default=None)


class AuthenticationStatus(BaseModel):
    """Whether the client is logged in, and how."""

    authenticated: bool
    authenticationMethod: str | None = None
    links: dict[str, Link] | None = Field(alias="_links", default=None)


class Registration(BaseModel):
    """What the server knows about someone who is creating an account or a new password."""

    id: int | None = None
    email: str | None = None
    # The uuid of the user, when there is already an account
    user: str | None = None
    registrationType: str | None = None
    netId: str | None = None
    registrationMetadata: dict[str, list[Metadata]] | None = None


class ResearcherProfile(BaseModel):
    """The link between a user and the item that describes them. Its id is the uuid of the user."""

    id: str
    # Whether everyone can see it
    visible: bool
    orcid: str | None = None
    links: dict[str, Link] | None = Field(alias="_links", default=None)


class DSpaceEPerson(DSpaceObject):
    """A user."""

    lastActive: datetime | None = None
    canLogIn: bool
    email: str
    requireCertificate: bool
    selfRegistered: bool | None = None
    netid: str | None = None


class SupportLevel(StrEnum):
    """How far the repository commits to keep files of a format usable."""

    UNKNOWN = "UNKNOWN"
    KNOWN = "KNOWN"
    SUPPORTED = "SUPPORTED"


class DSpaceBitstreamFormat(DSpaceObject):
    """A type of file that the repository recognizes by its extensions."""

    type: str = "bitstreamformat"
    shortDescription: str
    description: str | None = None
    mimetype: str
    supportLevel: SupportLevel = SupportLevel.UNKNOWN
    internal: bool = False
    extensions: list[str] = []


class DSpaceMetadataSchema(DSpaceObject):
    """A set of metadata fields with the same prefix, such as dc."""

    type: str = "metadataschema"
    prefix: str
    namespace: str


class DSpaceMetadataField(DSpaceObject):
    """A metadata field, such as title in the dc schema."""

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
    """A handle, DOI or other permanent name of an item."""

    value: str
    identifierType: str | None = None
    identifierStatus: str | None = None


class SortOption(BaseModel):
    """A way to sort results."""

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
    """A value in a browse index, such as an author, with the number of items that have it."""

    value: str
    count: int
    authority: str | None = None
    valueLang: str | None = None
    links: dict[str, Link] | None = Field(alias="_links", default=None)


class AccessConditionOption(BaseModel):
    """An access condition that the server lets people choose, such as openaccess, embargo or lease."""

    name: str
    hasStartDate: bool = False
    hasEndDate: bool = False
    maxStartDate: date | None = None
    maxEndDate: date | None = None


class AccessCondition(BaseModel):
    """Who can open an item or a file, such as AccessCondition(name="embargo", startDate=date(2030, 1, 1))."""

    name: str
    id: int | None = None
    startDate: date | None = None
    endDate: date | None = None


class SubmissionError(BaseModel):
    """Something that is missing or wrong in a submission, and in which parts of it."""

    # Such as error.validation.required or error.validation.license.required
    message: str
    # Such as /sections/traditionalpageone/dc.title
    paths: list[str] = []


class SubmissionFile(BaseModel):
    """A file in a submission. Its uuid is the one of the bitstream."""

    uuid: str
    metadata: dict[str, list[Metadata]] = {}
    accessConditions: list[AccessCondition] = []
    format: DSpaceBitstreamFormat | None = None
    sizeBytes: int | None = None
    checkSum: CheckSum | None = None
    url: str | None = None


class Submission(BaseModel):
    """What a WorkspaceItem, a WorkflowItem and an EditItem have in common."""

    id: int | str
    lastModified: datetime | None = None
    # The content of each section, which depends on its type. ``metadata`` and ``files`` have what most people need
    sections: dict[str, Any] = {}
    # What still has to be filled in or corrected
    errors: list[SubmissionError] = []
    type: str
    links: dict[str, Link] | None = Field(alias="_links", default=None)
    embedded: dict[str, Any] | None = Field(alias="_embedded", default=None)

    @property
    def metadata(self) -> dict[str, list[Metadata]]:
        """The metadata from every form of the submission together."""
        return {
            name: [Metadata(**value) for value in values]
            for section in self.sections.values()
            if isinstance(section, dict)
            for name, values in section.items()
            # Only names of metadata fields have dots
            if "." in name and isinstance(values, list)
        }

    @property
    def files(self) -> list[SubmissionFile]:
        """The uploaded files."""
        return [
            SubmissionFile(**file)
            for section in self.sections.values()
            if isinstance(section, dict)
            for file in section.get("files") or []
        ]


class WorkspaceItem(Submission):
    """A submission that the submitter has not finished yet."""

    id: int


class WorkflowItem(Submission):
    """A submission that is waiting for a review."""

    id: int


class EditItem(Submission):
    """An archived item that is being changed through the forms of a submission. Its id ends with the mode."""

    id: str


class EditItemMode(BaseModel):
    """A way to edit an archived item, such as FULL. Needs DSpace 10."""

    id: str
    name: str
    label: str | None = None
    submissionDefinition: str | None = None


class SubmissionSection(BaseModel):
    """A step of the submission, such as a form, the files or the license."""

    id: str
    # Such as submission-form, upload, license, cclicense or accessCondition
    sectionType: str
    header: str | None = None
    mandatory: bool = False
    # SUBMISSION or WORKFLOW when it is only for one of them
    scope: str | None = None
    visibility: dict[str, str | None] | None = None
    links: dict[str, Link] | None = Field(alias="_links", default=None)


class SubmissionDefinition(BaseModel):
    """The steps to submit an item to a collection."""

    id: str
    name: str
    isDefault: bool = False
    # Only there when a single definition was asked for
    sections: list[SubmissionSection] = []

    @model_validator(mode="before")
    @classmethod
    def _unwrap_sections(cls, data: Any) -> Any:
        if isinstance(data, dict) and "_embedded" in data:
            page = data["_embedded"].get("sections") or {}
            return {**data, "sections": (page.get("_embedded") or {}).get("sections") or []}
        return data


class SelectableMetadata(BaseModel):
    """A metadata field where the value of a form field can go."""

    metadata: str
    label: str | None = None
    controlledVocabulary: str | None = None
    # Whether only the values of the vocabulary are accepted
    closed: bool | None = None


class SelectableRelationship(BaseModel):
    """The relationship that a form field creates."""

    relationshipType: str
    filter: str | None = None
    searchConfiguration: str | None = None
    nameVariants: bool | None = None
    externalSources: list[str] | None = None


class FormField(BaseModel):
    """A field of a submission form, with what is needed to draw it."""

    label: str | None = None
    # The type of the input, such as onebox, textarea, dropdown, date or name, and its regular expression
    input: dict[str, Any] = {}
    mandatory: bool = False
    repeatable: bool = False
    mandatoryMessage: str | None = None
    hints: str | None = None
    style: str | None = None
    scope: str | None = None
    visibility: dict[str, str | None] | None = None
    selectableMetadata: list[SelectableMetadata] = []
    selectableRelationship: SelectableRelationship | None = None
    languageCodes: list[dict[str, str | None]] = []
    # The types of publication that it is for. Empty is all of them
    typeBind: list[str] = []


class FormRow(BaseModel):
    """The fields that are side by side in a form."""

    fields: list[FormField]


class SubmissionForm(BaseModel):
    """A page of a submission, with its fields."""

    id: str
    name: str
    rows: list[FormRow] = []

    @property
    def fields(self) -> list[FormField]:
        """The fields of every row."""
        return [field for row in self.rows for field in row.fields]


class SubmissionUploadOptions(BaseModel):
    """What the server accepts in the files of a submission."""

    id: str
    name: str | None = None
    # Whether there has to be at least one file
    required: bool = False
    maxSize: int | None = None
    accessConditionOptions: list[AccessConditionOption] | None = None


class SubmissionAccessOptions(BaseModel):
    """What the submitter can choose about who sees the item."""

    id: str
    canChangeDiscoverable: bool = False
    accessConditionOptions: list[AccessConditionOption] | None = None


class CreativeCommonsAnswer(BaseModel):
    """An answer to a question about a Creative Commons license."""

    id: str
    label: str | None = None
    description: str | None = None


class CreativeCommonsQuestion(BaseModel):
    """A question that decides which Creative Commons license it is."""

    id: str
    label: str | None = None
    description: str | None = None
    enums: list[CreativeCommonsAnswer] = []


class CreativeCommonsLicense(BaseModel):
    """A kind of Creative Commons license, with the questions to answer."""

    id: str
    name: str
    fields: list[CreativeCommonsQuestion] = []


class PotentialDuplicate(BaseModel):
    """An item with almost the same title as another one."""

    uuid: str
    title: str | None = None
    owningCollectionName: str | None = None
    workspaceItemId: int | None = None
    workflowItemId: int | None = None
    metadata: dict[str, list[Metadata]] = {}


class SupervisionType(StrEnum):
    """What the supervisors of a submission may do with it."""

    NONE = "NONE"
    # Read and change it
    EDITOR = "EDITOR"
    # Only read it
    OBSERVER = "OBSERVER"


class SupervisionOrder(BaseModel):
    """That a group supervises a submission."""

    id: int
    links: dict[str, Link] | None = Field(alias="_links", default=None)


class WorkflowAction(BaseModel):
    """What can be done with a task. The options are names such as submit_approve and submit_reject."""

    id: str
    options: list[str] = []
    advanced: bool = False
    advancedOptions: list[str] | None = None
    # What the advanced options need, such as the highest score or the group to choose a reviewer from
    advancedInfo: list[dict[str, Any]] | None = None


class WorkflowStep(BaseModel):
    """A step of a workflow, such as reviewstep, editstep or finaleditstep."""

    id: str
    # Only there when a single step was asked for
    actions: list[WorkflowAction] = []

    @model_validator(mode="before")
    @classmethod
    def _unwrap_actions(cls, data: Any) -> Any:
        if isinstance(data, dict) and "_embedded" in data:
            page = data["_embedded"].get("workflowactions") or {}
            return {**data, "actions": (page.get("_embedded") or {}).get("workflowactions") or []}
        return data


class WorkflowDefinition(BaseModel):
    """The steps that a submission goes through before it is archived."""

    name: str
    isDefault: bool = False


class PoolTask(BaseModel):
    """A review that someone can take."""

    id: int
    action: str | None = None
    type: str = "pooltask"
    links: dict[str, Link] | None = Field(alias="_links", default=None)


class ClaimedTask(BaseModel):
    """A review that someone took, and only they can do."""

    id: int
    type: str = "claimedtask"
    links: dict[str, Link] | None = Field(alias="_links", default=None)


class Version(BaseModel):
    """A version of an item. Each one is an item of its own."""

    id: int
    version: int
    created: datetime | None = None
    summary: str | None = None
    submitterName: str | None = None
    links: dict[str, Link] | None = Field(alias="_links", default=None)


class VersionHistory(BaseModel):
    """What brings the versions of an item together."""

    id: int
    # Whether there is a new version that is not archived yet. Only for who may create one
    draftVersion: bool | None = None


class EntityType(BaseModel):
    """A kind of item that can have relationships, such as Publication or Person."""

    id: int
    label: str


class RelationshipType(BaseModel):
    """How two kinds of items can be related, with a name from each side."""

    id: int
    # What the item on the right is to the one on the left, such as isAuthorOfPublication
    leftwardType: str
    # What the item on the left is to the one on the right, such as isPublicationOfAuthor
    rightwardType: str
    copyToLeft: bool = False
    copyToRight: bool = False
    leftMinCardinality: int | None = None
    leftMaxCardinality: int | None = None
    rightMinCardinality: int | None = None
    rightMaxCardinality: int | None = None
    links: dict[str, Link] | None = Field(alias="_links", default=None)


class Relationship(BaseModel):
    """That two items are related. The links leftItem and rightItem lead to them."""

    id: int
    # Where it is in the list of each item, starting at 0
    leftPlace: int | None = None
    rightPlace: int | None = None
    # How the name of the item on the left is written in the one on the right, when it is not the usual name
    leftwardValue: str | None = None
    # How the name of the item on the right is written in the one on the left
    rightwardValue: str | None = None
    links: dict[str, Link] | None = Field(alias="_links", default=None)


class Vocabulary(BaseModel):
    """A list of values to choose from."""

    id: str
    name: str
    # Whether it can be read without a filter
    scrollable: bool = False
    # Whether it is a tree
    hierarchical: bool = False
    preloadLevel: int | None = None


class VocabularyEntry(BaseModel):
    """A value of a vocabulary."""

    # Only in the entries of a tree
    id: str | None = None
    display: str | None = None
    value: str | None = None
    authority: str | None = None
    selectable: bool | None = None
    # Such as a note, the parent and whether it has children
    otherInformation: dict[str, str | None] | None = None


class ExternalSource(BaseModel):
    """Another service where DSpace can look for people, publications or journals, such as orcid or crossref."""

    id: str
    name: str
    hierarchical: bool = False


class ExternalSourceEntry(BaseModel):
    """Something found in an external source, which a submission can start from."""

    id: str
    display: str | None = None
    value: str | None = None
    externalSource: str | None = None
    metadata: dict[str, list[Metadata]] = {}
    links: dict[str, Link] | None = Field(alias="_links", default=None)


class DSpaceObjectList(BaseModel):
    """The objects of a page, in the attribute for their type. ``DSpaceResponsePage.objects`` works for any type."""

    communities: list[DSpaceCommunity] | None = None
    collections: list[DSpaceCollection] | None = None
    items: list[DSpaceItem] | None = None
    groups: list[DSpaceEPersonGroup] | None = None
    epersons: list[DSpaceEPerson] | None = None
    bundles: list[DSpaceBundle] | None = None
    bitstreams: list[DSpaceBitstream] | None = None
    sites: list[DSpaceSite] | None = None
    resourcepolicies: list[DSpaceResourcePolicy] | None = None
    features: list[Feature] | None = None
    authorizations: list[Authorization] | None = None
    bitstreamformats: list[DSpaceBitstreamFormat] | None = None
    metadataschemas: list[DSpaceMetadataSchema] | None = None
    metadatafields: list[DSpaceMetadataField] | None = None
    browses: list[BrowseIndex] | None = None
    entries: list[BrowseEntry] | None = None
    workspaceitems: list[WorkspaceItem] | None = None
    workflowitems: list[WorkflowItem] | None = None
    edititems: list[EditItem] | None = None
    edititemmodes: list[EditItemMode] | None = None
    pooltasks: list[PoolTask] | None = None
    claimedtasks: list[ClaimedTask] | None = None
    submissiondefinitions: list[SubmissionDefinition] | None = None
    submissionsections: list[SubmissionSection] | None = None
    submissionforms: list[SubmissionForm] | None = None
    submissionuploads: list[SubmissionUploadOptions] | None = None
    submissioncclicenses: list[CreativeCommonsLicense] | None = None
    workflowdefinitions: list[WorkflowDefinition] | None = None
    workflowsteps: list[WorkflowStep] | None = None
    supervisionorders: list[SupervisionOrder] | None = None
    duplicates: list[PotentialDuplicate] | None = None
    versions: list[Version] | None = None
    entitytypes: list[EntityType] | None = None
    relationshiptypes: list[RelationshipType] | None = None
    relationships: list[Relationship] | None = None
    vocabularies: list[Vocabulary] | None = None
    vocabularyentries: list[VocabularyEntry] | None = None
    externalsources: list[ExternalSource] | None = None
    externalsourceentries: list[ExternalSourceEntry] | None = None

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
                "specialGroups": "groups",
                # The contract says groups, and the server says subgroups
                "subgroups": "groups",
                "editItemResources": "edititems",
                "steps": "workflowsteps",
                "supervisionOrders": "supervisionorders",
                "potentialDuplicateResources": "duplicates",
                "entityTypes": "entitytypes",
                "vocabularyEntryDetails": "vocabularyentries",
                "children": "vocabularyentries",
                "externalSourceEntries": "externalsourceentries",
            }
            data = {names.get(key, key): value for key, value in data.items()}
            # The entries of a browse and of a vocabulary come under the same name
            if any(entry.get("type") == "vocabularyEntry" for entry in data.get("entries") or []):
                data["vocabularyentries"] = data.pop("entries")
        return data


class DSpacePageDetail(BaseModel):
    """Where a page is in the whole list. The first page is number 0."""

    size: int
    totalElements: int
    totalPages: int
    number: int


class DSpaceResponsePage(BaseModel):
    """One page of a list. ``DSpaceClient.iterate`` goes through all of them."""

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
    """The filters and sort options that a search accepts."""

    filters: list[SearchFilterOption] = []
    sortOptions: list[SortOption] = []
    defaultSortOption: SortOption | None = None


class FacetValue(BaseModel):
    """A value of a facet, with the number of results that have it."""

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
    """One result of a search."""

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
    """One page of the results of a search. ``DSpaceClient.iterate`` goes through all of them."""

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
        """The same as ``hits``, so that ``iterate`` works on searches too."""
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
    """The roles that a collection can have a group for."""

    ADMIN = "adminGroup"
    SUBMITTERS = "submittersGroup"
    ITEMREAD = "itemReadGroup"
    BITSTREAMREAD = "bitstreamReadGroup"
    WORKFLOW_REVIEWER = "workflowGroups/reviewer"
    WORKFLOW_REVIEWMANAGERS = "workflowGroups/reviewmanagers"
    WORKFLOW_EDITOR = "workflowGroups/editor"
    WORKFLOW_FINALEDITOR = "workflowGroups/finaleditor"
    WORKFLOW_SCOREREVIEWERS = "workflowGroups/scorereviewers"
