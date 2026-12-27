# Made from dspace/submission.py by scripts/make_async.py. Change that file instead of this one

from collections.abc import Iterable

from dspace._async._http import AsyncDSpaceHttp
from dspace._http import FileInput
from dspace._http import MetadataInput
from dspace._http import Ref
from dspace._http import file_part
from dspace._http import metadata_json
from dspace._http import ref_id
from dspace.dspace_objects import AccessCondition
from dspace.dspace_objects import CreativeCommonsLicense
from dspace.dspace_objects import DSpaceCollection
from dspace.dspace_objects import DSpaceEPerson
from dspace.dspace_objects import DSpaceEPersonGroup
from dspace.dspace_objects import DSpaceItem
from dspace.dspace_objects import DSpaceResponsePage
from dspace.dspace_objects import EditItem
from dspace.dspace_objects import EditItemMode
from dspace.dspace_objects import ExternalSourceEntry
from dspace.dspace_objects import MetadataPatch
from dspace.dspace_objects import PatchOperation
from dspace.dspace_objects import Submission
from dspace.dspace_objects import SubmissionAccessOptions
from dspace.dspace_objects import SubmissionDefinition
from dspace.dspace_objects import SubmissionForm
from dspace.dspace_objects import SubmissionNotifyOptions
from dspace.dspace_objects import SubmissionSection
from dspace.dspace_objects import SubmissionUploadOptions
from dspace.dspace_objects import SupervisionOrder
from dspace.dspace_objects import SupervisionType
from dspace.dspace_objects import WorkflowItem
from dspace.dspace_objects import WorkspaceItem
from dspace.submission import DEFINITIONS
from dspace.submission import EDIT_ITEMS
from dspace.submission import LICENSES
from dspace.submission import NOTIFY_OPTIONS
from dspace.submission import SUBMISSIONS
from dspace.submission import SUPERVISION
from dspace.submission import WORKFLOW_ITEMS
from dspace.submission import S
from dspace.submission import _path


class AsyncSubmissionMixin(AsyncDSpaceHttp):
    """Submissions, and the forms and options that they follow."""

    # Submissions that are not finished

    async def create_submission(self, collection: Ref) -> WorkspaceItem:
        """Start a submission to a collection. The item is only archived after ``submit``, and its review if any.

        To create an archived item at once, administrators can use ``create_item``.
        """
        return await self._post(WorkspaceItem, SUBMISSIONS, owningCollection=ref_id(collection))

    async def create_submission_from_file(
        self, collection: Ref, file: FileInput, name: str | None = None
    ) -> WorkspaceItem:
        """Start a submission from a file. When it describes one publication, such as in BibTeX, fill in the metadata.

        The file stays in the submission too.
        """
        with file_part(file, name) as part:
            params = {"owningCollection": ref_id(collection)}
            response = await self._request("POST", SUBMISSIONS, files={"file": part}, params=params)
        # The server answers with a list, but there is always one
        return WorkspaceItem(**response.json()["_embedded"]["workspaceitems"][0])

    async def create_submission_from_external_entry(self, collection: Ref, entry: ExternalSourceEntry) -> WorkspaceItem:
        """Start a submission from what was found in an external source. See ``search_external_source``."""
        response = await self._send_links(
            "POST", SUBMISSIONS, entry.links["self"].href, owningCollection=ref_id(collection)
        )
        return WorkspaceItem(**response.json())

    async def get_submissions(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every submission that is not finished. Only administrators can list them."""
        return await self._get_page(SUBMISSIONS, page, size)

    async def get_eperson_submissions(self, eperson: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The submissions that a user has not finished."""
        return await self._get_page(f"{SUBMISSIONS}/search/findBySubmitter", page, size, uuid=ref_id(eperson))

    async def get_submission(self, submission_id: Ref) -> WorkspaceItem:
        """Get a submission by its id. It also says what is missing, in ``errors``."""
        return await self._get(WorkspaceItem, f"{SUBMISSIONS}/{ref_id(submission_id)}")

    async def find_submission_of_item(self, item: Ref) -> WorkspaceItem | None:
        """The submission that an item is in, or None when it is already in the review or archived."""
        return await self._get_optional(WorkspaceItem, f"{SUBMISSIONS}/search/item", uuid=ref_id(item))

    async def submit(self, submission: Ref) -> WorkflowItem | None:
        """Finish a submission.

        Returns None when the item was archived at once, because the collection has no review. The server refuses it
        while the submission has ``errors``.
        """
        response = await self._send_links("POST", WORKFLOW_ITEMS, f"{SUBMISSIONS}/{ref_id(submission)}")
        return WorkflowItem(**response.json()) if response.content else None

    async def delete_submission(self, submission: Ref):
        """Delete a submission, with its item and files."""
        await self._request("DELETE", f"{SUBMISSIONS}/{ref_id(submission)}")

    # Filling in. These work for a submission, for one that is in the review, and for an archived item that is being
    # changed. They return it as it is after the change, with what is still missing

    async def fill_submission(self, submission: S, metadata: MetadataInput) -> S:
        """Set metadata fields, such as ``{"dc.title": "On light", "dc.date.issued": "2020"}``.

        The other fields stay as they are, and an empty list removes the values of a field. Only fields that are in
        the forms of the collection are accepted.

        A value without a ``securityLevel`` takes the one that it has in the submission, or the highest one of the field
        when the value is new. Use 0 to show it to everyone. Raises ValueError when the server hides a value of the
        field from the user, because the level is not known then.
        """
        forms = {}
        for section in (await self.get_submission_definition(await self.__definition_of(submission))).sections:
            if section.sectionType == "submission-form":
                for field in (await self.get_submission_form(section.id)).fields:
                    for one in [field, *(inside for row in field.rows for inside in row.fields)]:
                        for option in one.selectableMetadata:
                            forms.setdefault(option.metadata, section.id)
        if unknown := metadata.keys() - forms.keys():
            raise ValueError(f"These fields are not in the forms of this collection: {', '.join(sorted(unknown))}")
        current = submission.metadata
        patches = []
        for name, values in (await self.__with_security_levels(submission, metadata_json(metadata))).items():
            path = f"/sections/{forms[name]}/{name}"
            if values:
                patches.append(MetadataPatch(op=PatchOperation.ADD, path=path, value=values))
            elif name in current:
                patches.append(MetadataPatch(op=PatchOperation.REMOVE, path=path))
        return await self.patch_submission(submission, patches) if patches else submission

    async def __with_security_levels(self, submission: S, metadata: dict[str, list[dict]]) -> dict[str, list[dict]]:
        """Complete what the submission doesn't say. A value sent without its security level would be for everyone."""

        def complete(value: dict) -> dict:
            if "securityLevel" in value:
                return value
            same = [level for old, level in levels if old == value.get("value")]
            return {**value, "securityLevel": max(same or [level for _, level in levels])}

        unsure = [name for name, values in metadata.items() if any("securityLevel" not in value for value in values)]
        if not unsure or not await self._server_hides_languages():
            return metadata
        current = (await self.get_submission_item(submission)).metadata
        result = dict(metadata)
        for name in unsure:
            levels = [(value.value, value.securityLevel or 0) for value in current.get(name, [])]
            if len(levels) < len(submission.metadata.get(name, [])):
                raise ValueError(
                    f"The server hides values of {name} from this user. Writing it back could show them to everyone. "
                    "Give each value a securityLevel. If the submission changed in the meantime, get it again"
                )
            if any(level for _, level in levels):
                result[name] = [complete(value) for value in metadata[name]]
        return result

    async def upload_submission_file(self, submission: S, file: FileInput, name: str | None = None) -> S:
        """Add a file."""
        with file_part(file, name) as part:
            response = await self._request("POST", _path(submission), files={"file": part})
        return type(submission)(**response.json())

    async def remove_submission_file(self, submission: S, file: Ref) -> S:
        """Delete a file from it. file is one of ``submission.files``."""
        return await self.__patch_file(submission, file, PatchOperation.REMOVE, "")

    async def set_submission_file_metadata(self, submission: S, file: Ref, metadata: MetadataInput) -> S:
        """Describe a file, such as ``{"dc.title": "thesis.pdf", "dc.description": "Final version"}``."""
        patches = []
        section, index = self.__find_file(submission, file)
        for name, values in metadata_json(metadata).items():
            path = f"/sections/{section}/files/{index}/metadata/{name}"
            patches.append(MetadataPatch(op=PatchOperation.ADD, path=path, value=values))
        return await self.patch_submission(submission, patches)

    async def set_submission_file_access(self, submission: S, file: Ref, conditions: Iterable[AccessCondition]) -> S:
        """Say who can open a file. Without conditions, it is as the item.

        ``get_submission_upload_options`` has the conditions that the server accepts.
        """
        values = [condition.model_dump(mode="json", exclude_none=True) for condition in conditions]
        if values:
            return await self.__patch_file(submission, file, PatchOperation.ADD, "/accessConditions", values)
        return await self.__patch_file(submission, file, PatchOperation.REMOVE, "/accessConditions")

    async def set_submission_primary_file(self, submission: S, file: Ref | None) -> S:
        """Choose the file that is opened first, or none of them."""
        section = await self.__section_of_type(submission, "upload")
        path = f"/sections/{section}/primary"
        if file is None:
            return await self.patch_submission(submission, [MetadataPatch(op=PatchOperation.REMOVE, path=path)])
        patch = MetadataPatch(op=PatchOperation.ADD, path=path, value=ref_id(file))
        return await self.patch_submission(submission, [patch])

    async def accept_submission_license(self, submission: S, accept: bool = True) -> S:
        """Accept the license of the collection in the name of the submitter, or take it back.

        ``get_collection_license`` has its text. Ask the person before you accept it for them.
        """
        path = f"/sections/{await self.__section_of_type(submission, 'license')}/granted"
        return await self.patch_submission(submission, [MetadataPatch(op=PatchOperation.ADD, path=path, value=accept)])

    async def set_submission_cc_license(self, submission: S, uri: str | None) -> S:
        """Give the item a Creative Commons license, or take it away. ``find_cc_license_uri`` has the uri.

        Only for collections whose submission has this step.
        """
        path = f"/sections/{await self.__section_of_type(submission, 'cclicense')}/uri"
        operation = PatchOperation.REMOVE if uri is None else PatchOperation.ADD
        return await self.patch_submission(submission, [MetadataPatch(op=operation, path=path, value=uri)])

    async def set_submission_access(
        self,
        submission: S,
        conditions: Iterable[AccessCondition] | None = None,
        discoverable: bool | None = None,
    ) -> S:
        """Say who can open the item, and whether it can be found in searches. What is None stays as it is.

        Only for collections whose submission has this step. ``get_submission_access_options`` has the conditions that
        the server accepts.
        """
        section = await self.__section_of_type(submission, "accessCondition")
        patches = []
        if conditions is not None:
            values = [condition.model_dump(mode="json", exclude_none=True) for condition in conditions]
            path = f"/sections/{section}/accessConditions"
            operation = PatchOperation.ADD if values else PatchOperation.REMOVE
            patches.append(MetadataPatch(op=operation, path=path, value=values or None))
        if discoverable is not None:
            path = f"/sections/{section}/discoverable"
            patches.append(MetadataPatch(op=PatchOperation.REPLACE, path=path, value=discoverable))
        return await self.patch_submission(submission, patches) if patches else submission

    async def set_submission_notify_services(self, submission: S, pattern: str, services: Iterable[Ref]) -> S:
        """Ask COAR Notify services for something when the item is published, such as request-review.

        They replace the ones that were there. See ``find_notify_services``. Needs DSpace 8 or later.
        """
        path = f"/sections/{await self.__section_of_type(submission, 'coarnotify')}/{pattern}"
        section = submission.sections.get(path.split("/")[2]) or {}
        # From the last one, because the others move after each removal
        patches = [
            MetadataPatch(op=PatchOperation.REMOVE, path=f"{path}/{index}")
            for index in reversed(range(len(section.get(pattern) or [])))
        ]
        ids = [int(ref_id(service)) for service in services]
        if ids:
            patches.append(MetadataPatch(op=PatchOperation.ADD, path=f"{path}/-", value=ids))
        return await self.patch_submission(submission, patches) if patches else submission

    async def patch_submission(self, submission: S, patches: list[MetadataPatch]) -> S:
        """Change any part of it, with paths such as ``/sections/traditionalpageone/dc.title/0``."""
        return await self._patch(type(submission), _path(submission), patches)

    async def __patch_file(
        self,
        submission: S,
        file: Ref,
        operation: PatchOperation,
        path: str,
        value: list[dict] | None = None,
    ) -> S:
        section, index = self.__find_file(submission, file)
        patch = MetadataPatch(op=operation, path=f"/sections/{section}/files/{index}{path}", value=value)
        return await self.patch_submission(submission, [patch])

    def __find_file(self, submission: Submission, file: Ref) -> tuple[str, int]:
        for name, section in submission.sections.items():
            if isinstance(section, dict):
                for index, uploaded in enumerate(section.get("files") or []):
                    if uploaded["uuid"] == ref_id(file):
                        return name, index
        raise ValueError("The file is not in this submission")

    async def __section_of_type(self, submission: Submission, section_type: str) -> str:
        for section in (await self.get_submission_definition(await self.__definition_of(submission))).sections:
            if section.sectionType == section_type:
                return section.id
        raise ValueError(f"The submission to this collection has no step of the type {section_type}")

    async def __definition_of(self, submission: Submission) -> str:
        embedded = (submission.embedded or {}).get("submissionDefinition")
        if embedded:
            return embedded["id"]
        return (await self._get(SubmissionDefinition, f"{_path(submission)}/submissionDefinition")).id

    # What a submission belongs to

    async def get_submission_item(self, submission: Submission) -> DSpaceItem:
        """The item that a submission is about."""
        return await self._get(DSpaceItem, f"{_path(submission)}/item")

    async def get_submission_collection(self, submission: Submission) -> DSpaceCollection:
        """The collection that a submission is to."""
        return await self._get(DSpaceCollection, f"{_path(submission)}/collection")

    async def get_submission_submitter(self, submission: Submission) -> DSpaceEPerson | None:
        """The user who started a submission."""
        return await self._get_optional(DSpaceEPerson, f"{_path(submission)}/submitter")

    async def find_duplicates(self, item: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Items whose title is almost the same as the one of this item, in a submission or not.

        Needs DSpace 8.1 or later, with the detection of duplicates turned on.
        """
        return await self._get_page("api/submission/duplicates/search/findByItem", page, size, uuid=ref_id(item))

    # Supervision, where a group follows a submission before it is finished

    async def get_supervision_orders(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every supervision. Only administrators can list them."""
        return await self._get_page(SUPERVISION, page, size)

    async def get_supervision_order(self, order: Ref) -> SupervisionOrder:
        """Get a supervision by its id."""
        return await self._get(SupervisionOrder, f"{SUPERVISION}/{ref_id(order)}")

    async def get_item_supervision_orders(self, item: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The supervisions of the item of a submission."""
        return await self._get_page(f"{SUPERVISION}/search/byItem", page, size, uuid=ref_id(item))

    async def create_supervision_order(
        self, item: Ref, group: Ref, supervision_type: SupervisionType
    ) -> SupervisionOrder:
        """Let a group follow a submission, and change it if the type is EDITOR. item is the one in the submission."""
        params = {"uuid": ref_id(item), "group": ref_id(group), "type": supervision_type}
        return await self._post(SupervisionOrder, SUPERVISION, **params)

    async def delete_supervision_order(self, order: Ref):
        """End a supervision."""
        await self._request("DELETE", f"{SUPERVISION}/{ref_id(order)}")

    async def get_submission_supervision_orders(
        self, submission: WorkspaceItem, page: int = 0, size: int = 20
    ) -> DSpaceResponsePage:
        """The supervisions of a submission that is not finished."""
        return await self._get_page(f"{_path(submission)}/supervisionOrders", page, size)

    async def get_supervision_order_item(self, order: Ref) -> DSpaceItem:
        """The item that is supervised."""
        return await self._get(DSpaceItem, f"{SUPERVISION}/{ref_id(order)}/item")

    async def get_supervision_order_group(self, order: Ref) -> DSpaceEPersonGroup:
        """The group that supervises."""
        return await self._get(DSpaceEPersonGroup, f"{SUPERVISION}/{ref_id(order)}/group")

    # Archived items, through the forms of a submission

    async def get_edit_modes(self, item: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The ways that the current user can edit an archived item. Needs DSpace 10."""
        return await self._get_page(f"{EDIT_ITEMS}/search/findModesById", page, size, uuid=ref_id(item))

    async def get_edit_mode(self, item: Ref, mode: str) -> EditItemMode:
        """Get a way to edit an archived item by its name. Needs DSpace 10."""
        return await self._get(EditItemMode, f"api/core/edititemmodes/{ref_id(item)}:{ref_id(mode)}")

    async def get_edit_item(self, item: Ref, mode: str) -> EditItem:
        """Open an archived item to change it with ``fill_submission`` and the other methods. Needs DSpace 10."""
        return await self._get(EditItem, f"{EDIT_ITEMS}/{ref_id(item)}:{ref_id(mode)}")

    async def get_eperson_edit_items(self, eperson: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The archived items that a user submitted, without their content. Needs DSpace 10."""
        return await self._get_page(f"{EDIT_ITEMS}/search/findBySubmitter", page, size, uuid=ref_id(eperson))

    # What the server is set up to ask

    async def get_submission_definitions(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every way to submit that the server has. Use ``get_submission_definition`` for the steps."""
        return await self._get_page(DEFINITIONS, page, size)

    async def get_submission_definition(self, name: Ref) -> SubmissionDefinition:
        """Get a way to submit by its name, with its steps."""
        params = {"embed": "sections", "embed.size": "sections=100"}
        return await self._get(SubmissionDefinition, f"{DEFINITIONS}/{ref_id(name)}", **params)

    async def get_definition_of_submission(self, submission: Submission) -> SubmissionDefinition:
        """The way to submit that a submission follows, with its steps."""
        return await self.get_submission_definition(
            await self._get(SubmissionDefinition, f"{_path(submission)}/submissionDefinition")
        )

    async def get_submission_definition_sections(self, name: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The steps of a way to submit. ``get_submission_definition`` has them too."""
        # Without embed, the server answers that there is nothing
        return await self._get_page(f"{DEFINITIONS}/{ref_id(name)}/sections", page, size, embed="sections")

    async def find_submission_definition(self, collection: Ref) -> SubmissionDefinition:
        """How to submit to a collection, with its steps."""
        path = f"{DEFINITIONS}/search/findByCollection"
        return await self.get_submission_definition(
            await self._get(SubmissionDefinition, path, uuid=ref_id(collection))
        )

    async def get_submission_sections(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every step of every definition."""
        return await self._get_page("api/config/submissionsections", page, size)

    async def get_submission_section(self, name: Ref) -> SubmissionSection:
        """Get a step by its name."""
        return await self._get(SubmissionSection, f"api/config/submissionsections/{ref_id(name)}")

    async def get_submission_forms(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every form, with its fields."""
        return await self._get_page("api/config/submissionforms", page, size)

    async def get_submission_form(self, name: Ref) -> SubmissionForm:
        """Get a form, with its fields. It has the name of its step."""
        return await self._get(SubmissionForm, f"api/config/submissionforms/{ref_id(name)}")

    async def get_submission_uploads(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every set of options for the files."""
        return await self._get_page("api/config/submissionuploads", page, size)

    async def get_submission_upload_options(self, name: Ref = "upload") -> SubmissionUploadOptions:
        """The options for the files. They have the name of their step."""
        return await self._get(SubmissionUploadOptions, f"api/config/submissionuploads/{ref_id(name)}")

    async def get_submission_file_form(self, name: Ref = "upload") -> SubmissionForm:
        """The form that describes each file."""
        return await self._get(SubmissionForm, f"api/config/submissionuploads/{ref_id(name)}/metadata")

    async def get_submission_access_options(self, name: Ref = "itemAccessConditions") -> SubmissionAccessOptions:
        """The options for who sees the item. They have the name of their step."""
        return await self._get(SubmissionAccessOptions, f"api/config/submissionaccessoptions/{ref_id(name)}")

    async def get_all_submission_notify_options(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The requests to COAR Notify services of every step that has them. Needs DSpace 8 or later."""
        return await self._get_page(NOTIFY_OPTIONS, page, size)

    async def get_submission_notify_options(self, name: Ref = "coarnotify") -> SubmissionNotifyOptions:
        """The requests to COAR Notify services that a submission can have. Needs DSpace 8 or later."""
        return await self._get(SubmissionNotifyOptions, f"{NOTIFY_OPTIONS}/{ref_id(name)}")

    async def get_cc_licenses(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The Creative Commons licenses to choose from, with the questions to answer."""
        return await self._get_page(LICENSES, page, size)

    async def get_cc_license(self, license_id: Ref) -> CreativeCommonsLicense:
        """Get a Creative Commons license by its id."""
        return await self._get(CreativeCommonsLicense, f"{LICENSES}/{ref_id(license_id)}")

    async def find_cc_license_uri(self, license_id: Ref, answers: dict[str, str]) -> str:
        """The address of the license that fits the answers, such as ``{"commercial": "n", "derivatives": "sa"}``."""
        params = {f"answer_{question}": answer for question, answer in answers.items()}
        path = "api/config/submissioncclicenseUrls/search/rightsByQuestions"
        return (await self._request("GET", path, params={"license": ref_id(license_id), **params})).json()["url"]
