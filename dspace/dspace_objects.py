from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field


class DSpaceError(BaseModel):
    timestamp: datetime
    status: int
    error: str
    message: str
    path: str


class Link(BaseModel):
    href: str


class Metadata(BaseModel):
    value: str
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
    value: list[Metadata] | Metadata | str | None = None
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


class DSpaceObjectList(BaseModel):
    communities: list[DSpaceCommunity] | None = None
    collections: list[DSpaceCollection] | None = None
    items: list[DSpaceItem] | None = None
    groups: list[DSpaceEPersonGroup] | None = None
    epersons: list[DSpaceEPerson] | None = None
    bundles: list[DSpaceObject] | None = None
    resourcepolicies: list[DSpaceObject] | None = None


class DSpacePageDetail(BaseModel):
    size: int
    totalElements: int
    totalPages: int
    number: int


class DSpaceResponsePage(BaseModel):
    embedded: DSpaceObjectList | None = Field(alias="_embedded", default=None)
    links: dict[str, Link] = Field(alias="_links")
    page: DSpacePageDetail


class EndpointGroup(StrEnum):
    ADMIN = "adminGroup"
    SUBMITTERS = "submittersGroup"
    ITEMREAD = "itemReadGroup"
    BITSTREAMREAD = "bitstreamReadGroup"
    WORKFLOW_REVIEWER = "workflowGroups/reviewer"
    WORKFLOW_REVIEWMANAGERS = "workflowGroups/reviewmanagers"
    WORKFLOW_EDITOR = "workflowGroups/editor"
    WORKFLOW_FINALEDITOR = "workflowGroups/finaleditor"
