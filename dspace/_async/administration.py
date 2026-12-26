# Made from dspace/administration.py by scripts/make_async.py. Change that file instead of this one

import asyncio
import datetime
import json
import time
from contextlib import ExitStack
from pathlib import Path
from typing import Any

from dspace._async._http import AsyncDSpaceHttp
from dspace._http import FileInput
from dspace._http import Ref
from dspace._http import file_part
from dspace._http import ref_id
from dspace.administration import ALERTS
from dspace.administration import AUDIT_EVENTS
from dspace.administration import BULK_ACCESS
from dspace.administration import ITEM_FILTERS
from dspace.administration import PROCESSES
from dspace.administration import SCRIPTS
from dspace.administration import _alert_json
from dspace.dspace_objects import AccessCondition
from dspace.dspace_objects import AlertSessions
from dspace.dspace_objects import AuditEvent
from dspace.dspace_objects import BulkAccessOptions
from dspace.dspace_objects import DSpaceBitstream
from dspace.dspace_objects import DSpaceCollection
from dspace.dspace_objects import DSpaceItem
from dspace.dspace_objects import DSpaceResponsePage
from dspace.dspace_objects import Health
from dspace.dspace_objects import ItemFilter
from dspace.dspace_objects import MetadataSecurity
from dspace.dspace_objects import Process
from dspace.dspace_objects import ProcessStatus
from dspace.dspace_objects import Script
from dspace.dspace_objects import SystemWideAlert


class AsyncAdministrationMixin(AsyncDSpaceHttp):
    """Scripts, processes, alerts, the audit log and the state of the server."""

    # Scripts

    async def get_scripts(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The scripts that the user can run, such as metadata-export and curate."""
        return await self._get_page(SCRIPTS, page, size)

    async def get_script(self, name: Ref) -> Script:
        """Get a script by its name, with the parameters that it takes."""
        return await self._get(Script, f"{SCRIPTS}/{ref_id(name)}")

    async def run_script(
        self,
        name: Ref,
        parameters: dict[str, Any] | None = None,
        files: dict[str, FileInput | tuple[str, FileInput]] | None = None,
    ) -> Process:
        """Start a script on the server. It goes on by itself: ``wait_for_process`` waits until it is over.

        parameters are by name, such as ``{"-i": "123456789/2", "-a": True}``. True is for the ones without a value, and
        a list repeats a parameter. files are the ones that a parameter takes, such as ``{"-f": "items.csv"}``. A
        tuple gives the name of the file too, such as ``{"-f": ("items.csv", content)}``.
        """
        properties = []
        for parameter, values in (parameters or {}).items():
            for value in values if isinstance(values, list) else [values]:
                if value is True:
                    properties.append({"name": parameter})
                elif value is not False and value is not None:
                    properties.append({"name": parameter, "value": str(value)})
        with ExitStack() as stack:
            uploads = []
            for parameter, file in (files or {}).items():
                file_name, content = file if isinstance(file, tuple) else (None, file)
                if file_name is None and not isinstance(content, str | Path) and not hasattr(content, "name"):
                    file_name = parameter.strip("-")
                upload = stack.enter_context(file_part(content, file_name))
                uploads.append(("file", upload))
                # The script finds its file by the name
                properties.append({"name": parameter, "value": upload[0]})
            # As a part of a form even without files, because the server refuses the other types of request
            form = [("properties", (None, json.dumps(properties).encode())), *uploads]
            return Process(**(await self._request("POST", f"{SCRIPTS}/{ref_id(name)}/processes", files=form)).json())

    async def export_metadata(self, target: Ref, all_fields: bool = False) -> Process:
        """Write the metadata of an item, a collection or a community to a CSV file, to change it in a spreadsheet.

        The file is in ``get_process_files`` when the process is over. all_fields adds the ones that people don't
        usually change.
        """
        return await self.run_script("metadata-export", {"-i": ref_id(target), "-a": all_fields})

    async def import_metadata(
        self,
        file: FileInput,
        validate_only: bool = False,
        use_workflow: bool = False,
        notify: bool = False,
        use_template: bool = False,
    ) -> Process:
        """Change items from a CSV file, and create the ones that are new in it.

        validate_only says what would change, without changing it. The others are for the new items: whether they go
        through the review of the collection, whether that sends emails, and whether they start from the template.
        """
        options = {"-v": validate_only, "-w": use_workflow, "-n": notify, "-t": use_template}
        return await self.run_script("metadata-import", options, {"-f": file})

    async def export_items(
        self, target: DSpaceItem | DSpaceCollection, migrate: bool = False, exclude_files: bool = False
    ) -> Process:
        """Write an item, or every item of a collection, to a ZIP file in the Simple Archive Format.

        migrate leaves out what another server creates again, such as the handle.
        """
        options = {"-t": target.type.upper(), "-i": ref_id(target), "-n": 1, "-m": migrate, "-x": exclude_files}
        return await self.run_script("export", options)

    async def import_items(
        self,
        collection: Ref,
        file: FileInput,
        validate_only: bool = False,
        use_workflow: bool = False,
        notify: bool = False,
        use_template: bool = False,
    ) -> Process:
        """Add items to a collection from a ZIP file in the Simple Archive Format."""
        options = {
            "-a": True,
            "-c": ref_id(collection),
            "-v": validate_only,
            "-w": use_workflow,
            "-n": notify,
            "-p": use_template,
        }
        return await self.run_script("import", options, {"-z": file})

    async def run_curation_task(self, task: str, target: Ref | None = None) -> Process:
        """Run a curation task, such as checklinks, on an item, a collection, a community or everything."""
        return await self.run_script(
            "curate", {"-t": task, "-i": "all" if target is None else await self._handle(target)}
        )

    async def run_harvest(self, collection: Ref, start_over: bool = False) -> Process:
        """Copy what is new in another repository to a collection now. See ``set_collection_harvest``.

        start_over deletes every item of the collection first.
        """
        return await self.run_script("harvest", {"-o" if start_over else "-r": True, "-c": ref_id(collection)})

    async def _handle(self, target: Ref) -> str:
        # The curation tasks don't take uuids
        handle = target if isinstance(target, str) and "/" in target else getattr(target, "handle", None)
        if handle is None:
            response = await self._request("GET", "api/dso/find", params={"uuid": ref_id(target)})
            handle = (await self._request("GET", response.headers["Location"])).json()["handle"]
        return handle

    async def get_all_bulk_access_options(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every set of access conditions. Servers only have the one named default, for now."""
        return await self._get_page(BULK_ACCESS, page, size)

    async def get_bulk_access_options(self, name: str = "default") -> BulkAccessOptions:
        """The access conditions that ``change_access`` accepts."""
        return await self._get(BulkAccessOptions, f"{BULK_ACCESS}/{ref_id(name)}")

    async def change_access(
        self,
        targets: Ref | list[Ref],
        items: list[AccessCondition] | None = None,
        files: list[AccessCondition] | None = None,
        replace: bool = True,
        only_files: list[Ref] | None = None,
    ) -> Process:
        """Change who can open the items of a community or a collection, or some items, and their files.

        items and files are the new conditions, and what is None stays as it is. With replace, an empty list goes back
        to what the collection says. Without it, the conditions are added to the ones that exist. only_files limits it
        to some files, when there is a single item.
        """
        mode = "replace" if replace else "add"
        rules: dict[str, Any] = {}
        for name, conditions in ("item", items), ("bitstream", files):
            if conditions is not None:
                values = [condition.model_dump(mode="json", exclude_none=True) for condition in conditions]
                rules[name] = {"mode": mode, "accessConditions": values}
        if not rules:
            raise ValueError("items or files is needed")
        if only_files is not None:
            if files is None:
                raise ValueError("only_files goes with files")
            rules["bitstream"]["constraints"] = {"uuid": [ref_id(file) for file in only_files]}
        uuids = [ref_id(target) for target in (targets if isinstance(targets, list) else [targets])]
        content = json.dumps(rules).encode()
        return await self.run_script("bulk-access-control", {"-u": uuids}, {"-f": ("access.json", content)})

    # Processes

    async def get_processes(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every process, for administrators."""
        return await self._get_page(PROCESSES, page, size)

    async def get_own_processes(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The processes that the user started. Needs DSpace 7.6 or later."""
        return await self._get_page(f"{PROCESSES}/search/own", page, size)

    async def find_processes(
        self,
        script: str | None = None,
        user: Ref | None = None,
        status: ProcessStatus | None = None,
        page: int = 0,
        size: int = 20,
        sort: str | None = None,
    ) -> DSpaceResponsePage:
        """The processes of a script, of a user or with a status, for administrators. At least one of them is needed.

        sort can be startTime, endTime or creationTime, such as "startTime,desc".
        """
        user_id = None if user is None else ref_id(user)
        path = f"{PROCESSES}/search/byProperty"
        return await self._get_page(path, page, size, sort, scriptName=script, userId=user_id, processStatus=status)

    async def get_process(self, process: Ref) -> Process:
        """Get a process by its number, as it is now."""
        return await self._get(Process, f"{PROCESSES}/{ref_id(process)}")

    async def wait_for_process(self, process: Ref, timeout: float = 300, interval: float = 2) -> Process:
        """Wait until a process is over, and return it. It can have failed: see its ``processStatus``.

        It is checked every interval seconds, and after timeout seconds a TimeoutError is raised. The process goes on.
        """
        deadline = time.monotonic() + timeout
        while True:
            current = await self.get_process(process)
            if current.finished:
                return current
            if time.monotonic() + interval > deadline:
                raise TimeoutError(f"Process {current.processId} is still {current.processStatus}")
            await asyncio.sleep(interval)

    async def get_process_output(self, process: Ref) -> str:
        """What a process wrote, line by line. Older servers only have it when the process is over."""
        output = await self._get_optional(DSpaceBitstream, f"{PROCESSES}/{ref_id(process)}/output")
        if output is None:
            return ""
        async with self._stream(f"api/core/bitstreams/{ref_id(output)}/content") as response:
            return (await response.aread()).decode("utf-8", errors="replace")

    async def get_process_files(self, process: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The files that a process got and made. ``download_bitstream`` saves them."""
        return await self._get_page(f"{PROCESSES}/{ref_id(process)}/files", page, size)

    async def get_process_file_types(self, process: Ref) -> list[str]:
        """The types of the files of a process, such as inputfile and exportCSV."""
        response = await self._request("GET", f"{PROCESSES}/{ref_id(process)}/filetypes")
        return response.json()["values"]

    async def get_process_file(self, process: Ref, file_type: str) -> DSpaceBitstream:
        """The file of a process with a type, such as exportCSV."""
        # The contract says that the answer is the file, and the servers send a list with it
        data = (await self._request("GET", f"{PROCESSES}/{ref_id(process)}/files/{ref_id(file_type)}")).json()
        return DSpaceBitstream(**(data["_embedded"]["bitstreams"][0] if "_embedded" in data else data))

    async def delete_process(self, process: Ref):
        """Delete a process that is not running, with its files and what it wrote."""
        await self._request("DELETE", f"{PROCESSES}/{ref_id(process)}")

    # Alerts

    async def get_active_alerts(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The warnings that the site shows now. Anyone can see them."""
        return await self._get_page(f"{ALERTS}/search/active", page, size)

    async def get_alerts(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every warning, also the ones that are off, for administrators."""
        return await self._get_page(ALERTS, page, size)

    async def get_alert(self, alert: Ref) -> SystemWideAlert:
        """Get a warning by its number."""
        return await self._get(SystemWideAlert, f"{ALERTS}/{ref_id(alert)}")

    async def create_alert(
        self,
        message: str,
        active: bool = True,
        countdown_to: datetime.datetime | None = None,
        allow_sessions: AlertSessions = AlertSessions.ALL,
    ) -> SystemWideAlert:
        """Show a warning to everyone on the site, for administrators.

        DSpace only keeps one: when there is one already, change it with ``update_alert``. It can't be deleted, only
        turned off.
        """
        return await self._post(SystemWideAlert, ALERTS, _alert_json(message, active, countdown_to, allow_sessions))

    async def update_alert(self, alert: SystemWideAlert) -> SystemWideAlert:
        """Save the changes made to a warning. Set ``active`` to False to stop showing it."""
        body = _alert_json(alert.message, alert.active, alert.countdownTo, alert.allowSessions)
        return await self._put(SystemWideAlert, f"{ALERTS}/{ref_id(alert)}", body)

    # Audit

    async def get_audit_events(self, page: int = 0, size: int = 20, sort: str | None = None) -> DSpaceResponsePage:
        """Everything that was done to the content, for administrators. Needs DSpace 10 with ``audit.enabled``.

        sort can be "timeStamp,asc" or "timeStamp,desc".
        """
        return await self._get_page(AUDIT_EVENTS, page, size, sort)

    async def find_audit_events(
        self, target: Ref, page: int = 0, size: int = 20, sort: str | None = None
    ) -> DSpaceResponsePage:
        """What was done to something, or with it. See ``get_audit_events``."""
        return await self._get_page(f"{AUDIT_EVENTS}/search/findByObject", page, size, sort, object=ref_id(target))

    async def get_audit_event(self, event: Ref) -> AuditEvent:
        """Get an event by its id."""
        return await self._get(AuditEvent, f"{AUDIT_EVENTS}/{ref_id(event)}")

    # Server

    async def get_health(self, component: str | None = None) -> Health:
        """How the server is doing, or one of its parts, such as db. Only administrators see the parts."""
        return await self._get(Health, "actuator/health" + ("" if component is None else f"/{ref_id(component)}"))

    async def get_server_info(self) -> dict[str, Any]:
        """What the server says about how it is set up, for administrators."""
        return (await self._request("GET", "actuator/info")).json()

    async def get_configuration(self, name: str) -> list[str]:
        """The values of a setting. The server only shows the ones in its ``rest.properties.exposed``."""
        return (await self._request("GET", f"api/config/properties/{ref_id(name)}")).json()["values"]

    async def get_item_filters(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The rules that DSpace uses to choose items, for administrators. Needs DSpace 8 or later."""
        return await self._get_page(ITEM_FILTERS, page, size)

    async def get_item_filter(self, name: Ref) -> ItemFilter:
        """Get a rule by its name."""
        return await self._get(ItemFilter, f"{ITEM_FILTERS}/{ref_id(name)}")

    async def get_metadata_security(self, entity_type: str) -> MetadataSecurity:
        """The levels of security that the metadata of a kind of item can have. Needs DSpace 10 or later."""
        return await self._get(MetadataSecurity, f"api/core/securitysettings/{ref_id(entity_type)}")
