from datetime import date
from datetime import datetime
from enum import StrEnum
from typing import Any
from typing import Literal

from pydantic import AliasChoices
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import field_validator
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
    # Who can see the value, since DSpace 10: 0 or None is everyone, 1 is a group of trusted users, and 2 is the
    # administrators and the owner of the item, unless the server changed them. A value written without it is public
    securityLevel: int | None = None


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

    The number counts every value of the field, also the ones that the current user can't see. Only administrators see
    them all, so for others it can lead to another value.
    """

    model_config = ConfigDict(populate_by_name=True)

    op: PatchOperation
    path: str
    value: list[Metadata] | Metadata | bool | float | str | dict[str, Any] | list[dict[str, Any]] | list[int] | None = (
        None
    )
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


class OrcidMode(StrEnum):
    """Who sends the changes to ORCID: the server by itself from time to time, or the user one by one."""

    BATCH = "BATCH"
    MANUAL = "MANUAL"


class OrcidProfileData(StrEnum):
    """What ORCID can get from a profile."""

    # Other names, country and keywords
    BIOGRAPHICAL = "BIOGRAPHICAL"
    # Identifiers in other systems and addresses of other sites
    IDENTIFIERS = "IDENTIFIERS"


class OrcidSynchronization(BaseModel):
    """What a user chose to send to ORCID."""

    mode: OrcidMode | None = None
    # ALL or DISABLED
    publicationsPreference: str | None = None
    fundingsPreference: str | None = None
    profilePreferences: list[OrcidProfileData] | None = None


class ResearcherProfile(BaseModel):
    """The link between a user and the item that describes them. Its id is the uuid of the user."""

    id: str
    # Whether everyone can see it
    visible: bool
    # These two only exist after connecting the profile with ORCID
    orcid: str | None = None
    orcidSynchronization: OrcidSynchronization | None = None
    links: dict[str, Link] | None = Field(alias="_links", default=None)


class DSpaceEPerson(DSpaceObject):
    """A user."""

    lastActive: datetime | None = None
    canLogIn: bool
    # The server only shows it to the user and to administrators
    email: str | None = None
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
    # The one of its schema. Servers send it, and new fields don't have it yet
    prefix: str | None = None
    element: str
    qualifier: str | None = None
    scopeNote: str | None = None

    @property
    def full_name(self) -> str:
        """The name to use in metadata, such as dc.contributor.author."""
        return ".".join(part for part in (self.prefix, self.element, self.qualifier) if part)

    @model_validator(mode="before")
    @classmethod
    def _unwrap_schema(cls, data: Any) -> Any:
        schema = (data.get("_embedded") or {}).get("schema") if isinstance(data, dict) else None
        return {**data, "prefix": schema["prefix"]} if schema else data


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

    @field_validator("maxStartDate", "maxEndDate", mode="before")
    @classmethod
    def _without_time(cls, value: Any) -> Any:
        # DSpace 7 and 8 send a time too
        return value.partition("T")[0] if isinstance(value, str) else value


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
        """The metadata from every form of the submission together.

        The server leaves the ``securityLevel`` out here. ``get_submission_item`` has it.
        """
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
    # The fields inside a field that is a group, since DSpace 10. The first values of each one belong together, then the
    # second ones, and so on
    rows: "list[FormRow]" = []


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


class ProcessStatus(StrEnum):
    """How a process is going."""

    SCHEDULED = "SCHEDULED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class ScriptParameter(BaseModel):
    """Something that a script can be told, such as -i with the handle of a collection."""

    name: str
    nameLong: str | None = None
    description: str | None = None
    # string, date, boolean, file or output
    type: str | None = None
    mandatory: bool = False


class Script(BaseModel):
    """A task that the server can run, such as metadata-export or curate."""

    id: str
    name: str
    description: str | None = None
    parameters: list[ScriptParameter] = []


class ProcessParameter(BaseModel):
    """What a process was told when it started."""

    name: str
    value: str | None = None


class Process(BaseModel):
    """A script that is running, or that ran."""

    processId: int
    scriptName: str
    # None when the server refused what the script was told, and keeps a process that never started
    processStatus: ProcessStatus | None = None
    userId: str | None = None
    creationTime: datetime | None = None
    startTime: datetime | None = None
    endTime: datetime | None = None
    parameters: list[ProcessParameter] = []
    links: dict[str, Link] | None = Field(alias="_links", default=None)

    @property
    def id(self) -> int:
        """The same as ``processId``."""
        return self.processId

    @property
    def finished(self) -> bool:
        """Whether it is over, well or not. One that never started is over too."""
        return self.processStatus not in (ProcessStatus.SCHEDULED, ProcessStatus.RUNNING)


class AlertSessions(StrEnum):
    """Who may use the site during an alert."""

    ALL = "all"
    # Whoever is logged in already, and administrators
    CURRENT = "current"
    ADMIN = "admin"


class SystemWideAlert(BaseModel):
    """A warning that the site shows to everyone, such as one about maintenance."""

    alertId: int
    message: str | None = None
    active: bool = False
    # The time that the site counts down to
    countdownTo: datetime | None = None
    allowSessions: str | None = None

    @property
    def id(self) -> int:
        """The same as ``alertId``."""
        return self.alertId


class AuditEvent(BaseModel):
    """Something that was done to the content: by whom, to what and when.

    The subject is what changed, and the object is the other thing involved, such as a file that was added.
    """

    id: str
    eventType: str | None = None
    timeStamp: datetime | None = None
    epersonUUID: str | None = None
    subjectUUID: str | None = None
    subjectType: str | None = None
    objectUUID: str | None = None
    objectType: str | None = None
    detail: str | None = None
    # What changed in the metadata
    metadataField: str | None = None
    value: str | None = None
    authority: str | None = None
    confidence: int | None = None
    place: int | None = None
    action: str | None = None
    checksum: str | None = None


class Health(BaseModel):
    """How the server is doing: UP, UP_WITH_ISSUES, OUT_OF_SERVICE or DOWN."""

    status: str
    # Each part of the server, such as db and solrSearchCore. Only administrators see them
    components: dict[str, "Health"] = {}
    details: dict[str, Any] = {}


class ItemFilter(BaseModel):
    """A rule that says which items something applies to. DSpace uses them for DOIs, among others."""

    id: str


class BulkAccessOptions(BaseModel):
    """The access conditions that ``change_access`` accepts."""

    id: str
    itemAccessConditionOptions: list[AccessConditionOption] = []
    bitstreamAccessConditionOptions: list[AccessConditionOption] = []


class MetadataSecurity(BaseModel):
    """The levels of security that the metadata of a kind of item can have."""

    metadataSecurityDefault: list[int] = []
    # For the fields with levels of their own
    metadataCustomSecurity: dict[str, list[int]] = {}


class UsageReportType(StrEnum):
    """What a usage report counts."""

    TOTAL_VISITS = "TotalVisits"
    TOTAL_VISITS_PER_MONTH = "TotalVisitsPerMonth"
    # Only for items
    TOTAL_DOWNLOADS = "TotalDownloads"
    TOP_COUNTRIES = "TopCountries"
    TOP_CITIES = "TopCities"


class UsageReportPoint(BaseModel):
    """A line of a usage report, such as a month, a country or an item."""

    id: str | None = None
    label: str | None = None
    type: str | None = None
    # Usually only "views"
    values: dict[str, int] = {}


class UsageReport(BaseModel):
    """How much something was visited or downloaded."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    reportType: str | None = Field(alias="report-type", default=None)
    points: list[UsageReportPoint] = []


class ReportFilter(StrEnum):
    """What the content reports can look for in the items."""

    IS_ITEM = "is_item"
    IS_WITHDRAWN = "is_withdrawn"
    IS_NOT_WITHDRAWN = "is_not_withdrawn"
    IS_DISCOVERABLE = "is_discoverable"
    IS_NOT_DISCOVERABLE = "is_not_discoverable"
    HAS_MULTIPLE_ORIGINALS = "has_multiple_originals"
    HAS_NO_ORIGINALS = "has_no_originals"
    HAS_ONE_ORIGINAL = "has_one_original"
    HAS_DOC_ORIGINAL = "has_doc_original"
    HAS_IMAGE_ORIGINAL = "has_image_original"
    HAS_UNSUPPORTED_TYPE = "has_unsupp_type"
    HAS_MIXED_ORIGINAL = "has_mixed_original"
    HAS_PDF_ORIGINAL = "has_pdf_original"
    HAS_JPEG_ORIGINAL = "has_jpg_original"
    HAS_SMALL_PDF = "has_small_pdf"
    HAS_LARGE_PDF = "has_large_pdf"
    HAS_DOC_WITHOUT_TEXT = "has_doc_without_text"
    HAS_ONLY_SUPPORTED_IMAGE_TYPE = "has_only_supp_image_type"
    HAS_UNSUPPORTED_IMAGE_TYPE = "has_unsupp_image_type"
    HAS_ONLY_SUPPORTED_DOC_TYPE = "has_only_supp_doc_type"
    HAS_UNSUPPORTED_DOC_TYPE = "has_unsupp_doc_type"
    HAS_UNSUPPORTED_BUNDLE = "has_unsupported_bundle"
    HAS_SMALL_THUMBNAIL = "has_small_thumbnail"
    HAS_ORIGINAL_WITHOUT_THUMBNAIL = "has_original_without_thumbnail"
    HAS_INVALID_THUMBNAIL_NAME = "has_invalid_thumbnail_name"
    HAS_NON_GENERATED_THUMBNAIL = "has_non_generated_thumb"
    NO_LICENSE = "no_license"
    HAS_LICENSE_DOCUMENTATION = "has_license_documentation"
    HAS_RESTRICTED_ORIGINAL = "has_restricted_original"
    HAS_RESTRICTED_THUMBNAIL = "has_restricted_thumbnail"
    HAS_RESTRICTED_METADATA = "has_restricted_metadata"


class ReportCondition(BaseModel):
    """What the metadata of the items in a report must have, such as dc.title contains light.

    The operators are exists, doesnt_exist, equals, not_equals, like, not_like, contains, doesnt_contain, matches and
    doesnt_match.
    """

    field: str
    operator: str
    value: str = ""


class CollectionReportLine(BaseModel):
    """How many items of a collection match each filter of a report."""

    label: str | None = None
    handle: str | None = None
    community_label: str | None = None
    community_handle: str | None = None
    nb_total_items: int = 0
    all_filters_value: int = 0
    values: dict[str, int] = {}


class CollectionReport(BaseModel):
    """How many items match some filters, by collection and in all of them."""

    collections: list[CollectionReportLine] = []
    summary: CollectionReportLine | None = None


class ReportItem(DSpaceItem):
    """An item in a report, with the collection that it is in."""

    # The server calls it filtered-item, but it is the same item as anywhere else
    type: Literal["item"] = "item"
    owningCollection: DSpaceCollection | None = None

    @field_validator("type", mode="before")
    @classmethod
    def _same_type(cls, value: str) -> str:
        return "item"


class ItemReport(BaseModel):
    """A page of the items that match a report."""

    items: list[ReportItem] = []
    # How many match the conditions, before the filters. The filters can leave a page with fewer items, or none
    itemCount: int = 0


class Frequency(StrEnum):
    """How often a subscription sends an email."""

    DAILY = "D"
    WEEKLY = "W"
    MONTHLY = "M"


class SubscriptionParameter(BaseModel):
    """A setting of a subscription. For now there is only its frequency."""

    name: str
    value: str


class Subscription(BaseModel):
    """That a user gets an email about what is new in a community or collection."""

    id: int
    subscriptionType: str | None = None
    subscriptionParameterList: list[SubscriptionParameter] = []

    @property
    def frequencies(self) -> list[Frequency]:
        """How often it sends an email."""
        return [Frequency(item.value) for item in self.subscriptionParameterList if item.name == "frequency"]


class CopyRequest(BaseModel):
    """A request from a reader for files that are not open to them."""

    id: int
    itemId: str | None = None
    # Without it, the request is for every file of the item
    bitstreamId: str | None = None
    allfiles: bool = False
    requestName: str | None = None
    requestEmail: str | None = None
    requestMessage: str | None = None
    requestDate: datetime | None = None
    expires: datetime | None = None
    # Whoever has the token can answer the request
    token: str | None = None
    # When there is no date yet, nobody answered
    decisionDate: datetime | None = None
    acceptRequest: bool = False
    # Whoever has this one can download the files. DSpace 9 or later
    accessToken: str | None = None
    accessExpiry: datetime | None = None
    accessExpired: bool = False


class OrcidQueueEntry(BaseModel):
    """Something that is waiting to go to ORCID."""

    id: int
    # The item of the profile, and the item that changed. It is the same one for a change in the profile
    profileItemId: str | None = None
    entityId: str | None = None
    description: str | None = None
    # Publication, Project, or a part of the profile, such as KEYWORDS
    recordType: str | None = None
    # INSERT, UPDATE or DELETE
    operation: str | None = None


class OrcidHistoryEntry(BaseModel):
    """What came out of sending something to ORCID."""

    id: int
    profileItemId: str | None = None
    entityId: str | None = None
    # The HTTP status that ORCID answered with
    status: int | None = None
    # The number of the record at ORCID
    putCode: str | None = None
    timestamp: datetime | None = None
    responseMessage: str | None = None

    @property
    def successful(self) -> bool:
        """Whether ORCID accepted it. When it didn't, ``responseMessage`` says why, and it stays in the queue."""
        return self.status is not None and 200 <= self.status < 300


class QualitySource(BaseModel):
    """Who sends quality assurance events, such as openaire, coar-notify or DSpaceUsers."""

    # With the uuid of the item after a colon, in the answers about one item
    id: str
    lastEvent: datetime | None = None
    totalEvents: int = 0


class QualityTopic(BaseModel):
    """A kind of quality assurance event of a source, such as that the abstract is missing."""

    # The source, the name with ! in place of /, and the uuid of the item in the answers about one item
    id: str
    name: str
    lastEvent: datetime | None = None
    totalEvents: int = 0


class QualityEventStatus(StrEnum):
    """What was decided about a quality assurance event."""

    PENDING = "PENDING"
    # Changes the item as the event says
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    # Neither right nor wrong, but not wanted
    DISCARDED = "DISCARDED"


class QualityEvent(BaseModel):
    """Something that could be better in an item, according to a quality assurance source."""

    id: str
    source: str | None = None
    # How the source calls the item
    originalId: str | None = None
    title: str | None = None
    topic: str
    # From 0 to 1, how sure the source is
    trust: float | None = None
    eventDate: datetime | None = None
    status: QualityEventStatus
    # What is missing or wrong. It depends on the source and on the topic
    message: dict[str, Any] = {}
    links: dict[str, Link] | None = Field(alias="_links", default=None)

    @field_validator("message", mode="before")
    @classmethod
    def _only_what_it_has(cls, value: Any) -> Any:
        # The server sends every name that a message can have
        return {name: content for name, content in (value or {}).items() if content is not None}


class CorrectionType(BaseModel):
    """Something that a user can ask the managers to do with an item, such as request-withdrawn."""

    id: str
    topic: str | None = None


class SuggestionSource(BaseModel):
    """A service that finds publications of the people in the repository, such as openaire."""

    id: str
    # How many people have suggestions from it
    total: int = 0


class SuggestionTarget(BaseModel):
    """A person that a source has suggestions for."""

    # The source and the uuid of the item of the person
    id: str
    display: str | None = None
    source: str
    # How many suggestions there are
    total: int = 0


class SuggestionEvidence(BaseModel):
    """One of the reasons to believe that a publication belongs to a person."""

    score: float | None = None
    notes: str | None = None


class Suggestion(BaseModel):
    """A publication, found in another service, that may belong to a person in the repository."""

    id: str
    display: str | None = None
    source: str
    # From 0 to 100, how likely it is
    score: float | None = None
    evidences: dict[str, SuggestionEvidence] = {}
    metadata: dict[str, list[Metadata]] = {}
    # Where the publication is in the external sources of the server
    externalSourceUri: str | None = None


class NotifyPattern(BaseModel):
    """A request that a COAR Notify service accepts, such as request-review or request-endorsement."""

    pattern: str
    # The name of a filter in the settings of the server. Only the items that pass it can go in a request. Empty is for
    # any item, and the server fails with null in its place
    constraint: str = ""
    # Whether every new item that passes the filter goes, without anybody asking
    automatic: bool = False

    @field_validator("constraint", mode="before")
    @classmethod
    def _none_is_empty(cls, value: Any) -> Any:
        return value or ""


class NotifyService(BaseModel):
    """Another system that exchanges COAR Notify messages with the repository, such as one for peer reviews."""

    id: int
    name: str
    description: str | None = None
    # A page about the service
    url: str | None = None
    # Where the service receives the messages
    ldnUrl: str | None = None
    enabled: bool = False
    # From 0 to 1, how much the managers trust it
    score: float | None = None
    # The addresses that its messages can come from
    lowerIp: str | None = None
    upperIp: str | None = None
    notifyServiceInboundPatterns: list[NotifyPattern] = []
    # DSpace 9 or later
    usesActorEmailId: bool | None = None

    @field_validator("notifyServiceInboundPatterns", mode="before")
    @classmethod
    def _none_is_empty(cls, value: Any) -> Any:
        return value or []


class NotifyMessage(BaseModel):
    """A COAR Notify message that the repository sent or received."""

    id: str
    notificationId: str | None = None
    # Incoming or Outgoing
    notificationType: str | None = None
    queueStatus: int | None = None
    # Such as QUEUE_STATUS_PROCESSED, QUEUE_STATUS_FAILED and QUEUE_STATUS_UNTRUSTED
    queueStatusLabel: str | None = None
    queueAttempts: int | None = None
    queueLastStartTime: datetime | None = None
    queueTimeout: datetime | None = None
    # The uuids of the items that it is about
    context: str | None = None
    object: str | None = None
    # The ids of the services that it came from and goes to. The one that is the repository itself is None
    origin: int | None = None
    target: int | None = None
    inReplyTo: str | None = None
    activityStreamType: str | None = None
    coarNotifyType: str | None = None
    # The message itself, as JSON
    message: str | None = None


class NotifyRequest(BaseModel):
    """What came of asking a service for something about an item, such as a review."""

    serviceName: str | None = None
    serviceUrl: str | None = None
    offerType: str | None = None
    # REQUESTED, ACCEPTED or REJECTED
    status: str | None = None


class SubmissionNotifyPattern(BaseModel):
    """A request that people can make in a submission."""

    pattern: str
    # Whether it can go to more than one service
    multipleRequest: bool = False


class SubmissionNotifyOptions(BaseModel):
    """The requests to COAR Notify services that people can make in a submission."""

    id: str
    patterns: list[SubmissionNotifyPattern] = []


class HarvestType(StrEnum):
    """What a collection copies from another repository."""

    NONE = "NONE"
    METADATA_ONLY = "METADATA_ONLY"
    # With links to the files, which stay in the other repository
    METADATA_AND_REF = "METADATA_AND_REF"
    METADATA_AND_BITSTREAMS = "METADATA_AND_BITSTREAMS"


class HarvestSettings(BaseModel):
    """Where a collection copies its items from, and how the last time went."""

    harvest_type: HarvestType = HarvestType.NONE
    # The address of the OAI-PMH server of the other repository
    oai_source: str | None = None
    # A set of that server, or "all"
    oai_set_id: str | None = None
    metadata_config_id: str | None = None
    # READY, BUSY, QUEUED, OAI_ERROR or UNKNOWN_ERROR
    harvest_status: str | None = None
    harvest_message: str | None = None
    harvest_start_time: datetime | None = None
    last_harvested: datetime | None = None


class HarvestFormat(BaseModel):
    """A metadata format that the server understands when it copies items from another repository."""

    id: str
    label: str | None = None
    # The contract says nameSpace, and the server says namespace
    namespace: str | None = Field(default=None, validation_alias=AliasChoices("namespace", "nameSpace"))


class TypedLink(BaseModel):
    """A link of Signposting, which tells machines what the other page is to this one."""

    href: str
    # Such as author, cite-as, item, describedby and license
    rel: str | None = None
    type: str | None = None
    profile: str | None = None


class CaptchaChallenge(BaseModel):
    """A sum that takes a moment to solve, which keeps spammers away. ``solve_captcha`` does it."""

    algorithm: str
    challenge: str
    salt: str
    signature: str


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
    processes: list[Process] | None = None
    scripts: list[Script] | None = None
    systemwidealerts: list[SystemWideAlert] | None = None
    auditevents: list[AuditEvent] | None = None
    itemfilters: list[ItemFilter] | None = None
    bulkaccessconditionoptions: list[BulkAccessOptions] | None = None
    usagereports: list[UsageReport] | None = None
    subscriptions: list[Subscription] | None = None
    orcidqueues: list[OrcidQueueEntry] | None = None
    qualityassurancesources: list[QualitySource] | None = None
    qualityassurancetopics: list[QualityTopic] | None = None
    qualityassuranceevents: list[QualityEvent] | None = None
    correctiontypes: list[CorrectionType] | None = None
    suggestionsources: list[SuggestionSource] | None = None
    suggestiontargets: list[SuggestionTarget] | None = None
    suggestions: list[Suggestion] | None = None
    ldnservices: list[NotifyService] | None = None
    ldnmessages: list[NotifyMessage] | None = None
    submissioncoarnotifyconfigs: list[SubmissionNotifyOptions] | None = None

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
                "files": "bitstreams",
                "orcidQueues": "orcidqueues",
                "messages": "ldnmessages",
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


# What a search can find besides those, such as with the configurations workspace, workflow and supervision
SEARCH_TYPES: dict[str, type[BaseModel]] = {
    **OBJECT_TYPES,
    "claimedtask": ClaimedTask,
    "message": NotifyMessage,
    "pooltask": PoolTask,
    "workflowitem": WorkflowItem,
    "workspaceitem": WorkspaceItem,
}


class SearchHit(BaseModel):
    """One result of a search."""

    object: DSpaceObject | WorkspaceItem | WorkflowItem | PoolTask | ClaimedTask | NotifyMessage
    # The parts of the metadata that matched, by field, with the matches between <em> and </em>
    hitHighlights: dict[str, list[str]] = {}

    @model_validator(mode="before")
    @classmethod
    def _unwrap_object(cls, data: Any) -> Any:
        data = _lift(data, object=("_embedded", "indexableObject"))
        if isinstance(data.get("object"), dict):
            found = data["object"]
            data["object"] = SEARCH_TYPES.get(found.get("type", ""), DSpaceObject)(**found)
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
            hits = (results.get("_embedded") or {}).get("objects") or []
            data |= {
                # The search index can still have something that was deleted, and then the server sends no object
                "hits": [hit for hit in hits if (hit.get("_embedded") or {}).get("indexableObject")],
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
