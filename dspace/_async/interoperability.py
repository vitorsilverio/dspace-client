# Made from dspace/interoperability.py by scripts/make_async.py. Change that file instead of this one

from collections.abc import Iterable
from typing import Any

from dspace._async._http import AsyncDSpaceHttp
from dspace._http import Ref
from dspace._http import _to_json
from dspace._http import ref_id
from dspace.dspace_objects import DSpaceResponsePage
from dspace.dspace_objects import HarvestFormat
from dspace.dspace_objects import HarvestSettings
from dspace.dspace_objects import HarvestType
from dspace.dspace_objects import Identifier
from dspace.dspace_objects import MetadataPatch
from dspace.dspace_objects import NotifyMessage
from dspace.dspace_objects import NotifyPattern
from dspace.dspace_objects import NotifyRequest
from dspace.dspace_objects import NotifyService
from dspace.dspace_objects import PatchOperation
from dspace.dspace_objects import TypedLink
from dspace.interoperability import COLLECTIONS
from dspace.interoperability import NOTIFY_MESSAGES
from dspace.interoperability import NOTIFY_SERVICES


class AsyncInteroperabilityMixin(AsyncDSpaceHttp):
    """COAR Notify, OAI-PMH harvesting, DOI and Signposting."""

    # COAR Notify: messages to and from other systems, such as to ask for a peer review. Needs DSpace 8 or later, with
    # ``ldn.enabled``

    async def get_notify_services(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The systems that the repository exchanges messages with."""
        return await self._get_page(NOTIFY_SERVICES, page, size)

    async def get_notify_service(self, service: Ref) -> NotifyService:
        """Get a COAR Notify service by its id."""
        return await self._get(NotifyService, f"{NOTIFY_SERVICES}/{ref_id(service)}")

    async def find_notify_service(self, inbox: str) -> NotifyService | None:
        """The service that receives its messages at an address, or None."""
        return await self._get_optional(NotifyService, f"{NOTIFY_SERVICES}/search/byLdnUrl", ldnUrl=inbox)

    async def find_notify_services(self, pattern: str, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The enabled services that people can choose for a request, such as request-review, in a submission."""
        return await self._get_page(f"{NOTIFY_SERVICES}/search/byInboundPattern", page, size, pattern=pattern)

    async def create_notify_service(
        self,
        name: str,
        inbox: str,
        lower_ip: str,
        upper_ip: str,
        url: str | None = None,
        description: str | None = None,
        patterns: Iterable[NotifyPattern] = (),
        score: float | None = None,
        enabled: bool = True,
        uses_actor_email_id: bool = False,
    ) -> NotifyService:
        """Exchange messages with another system.

        inbox is the address where it receives messages, and its own can only come from the addresses between lower_ip
        and upper_ip. patterns are the requests that it accepts, and score, from 0 to 1, is how much to trust it.
        uses_actor_email_id sends the email of the submitter in the requests, and needs DSpace 9 or later.
        """
        service = {
            "name": name,
            "ldnUrl": inbox,
            "lowerIp": lower_ip,
            "upperIp": upper_ip,
            "url": url,
            "description": description,
            "score": score,
            "enabled": enabled,
            "notifyServiceInboundPatterns": [_to_json(pattern) for pattern in patterns],
        }
        if uses_actor_email_id:
            service["usesActorEmailId"] = True
        return await self._post(NotifyService, NOTIFY_SERVICES, service)

    async def update_notify_service(self, service: NotifyService) -> NotifyService:
        """Change a service to be like the one given, except for usesActorEmailId, which the server doesn't change."""
        current = await self.get_notify_service(service)
        patches = []
        for name in ("name", "ldnUrl", "lowerIp", "upperIp", "enabled"):
            value = getattr(service, name)
            if value != getattr(current, name):
                path = "/ldnurl" if name == "ldnUrl" else f"/{name}"
                patches.append(MetadataPatch(op=PatchOperation.REPLACE, path=path, value=value))
        for name in ("url", "description", "score"):
            value = getattr(service, name)
            if value != getattr(current, name):
                # The server doesn't replace the score of a service without a description
                if getattr(current, name) is not None:
                    patches.append(MetadataPatch(op=PatchOperation.REMOVE, path=f"/{name}"))
                if value is not None:
                    patches.append(MetadataPatch(op=PatchOperation.ADD, path=f"/{name}", value=value))
        if service.notifyServiceInboundPatterns != current.notifyServiceInboundPatterns:
            # Not all at once, which the server does in another way than the contract says
            path = "notifyServiceInboundPatterns"
            if current.notifyServiceInboundPatterns:
                patches.append(MetadataPatch(op=PatchOperation.REMOVE, path=path))
            for pattern in service.notifyServiceInboundPatterns:
                patches.append(MetadataPatch(op=PatchOperation.ADD, path=f"{path}/-", value=_to_json(pattern)))
        return await self._patch(NotifyService, f"{NOTIFY_SERVICES}/{ref_id(service)}", patches) if patches else current

    async def delete_notify_service(self, service: Ref):
        """Stop exchanging messages with a service, and forget it."""
        await self._request("DELETE", f"{NOTIFY_SERVICES}/{ref_id(service)}")

    async def get_notify_messages(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The messages that the repository sent and received. Only administrators can see them."""
        return await self._get_page(NOTIFY_MESSAGES, page, size)

    async def get_notify_message(self, message: Ref) -> NotifyMessage:
        """Get a COAR Notify message by its id, such as ``urn:uuid:94ecae35-dcfd-4182-8550-22c7164fe23f``."""
        return await self._get(NotifyMessage, f"{NOTIFY_MESSAGES}/{ref_id(message)}")

    async def retry_notify_message(self, message: Ref) -> NotifyMessage:
        """Send or read a message again, such as one that failed. The server does it in a few minutes."""
        return await self._post(NotifyMessage, f"{NOTIFY_MESSAGES}/{ref_id(message)}/enqueueretry")

    async def get_notify_requests(self, item: Ref) -> list[NotifyRequest]:
        """What was asked from services about an item, and what they answered."""
        answer = (await self._request("GET", f"api/ldn/notifyrequests/{ref_id(item)}")).json()
        return [NotifyRequest(**request) for request in answer.get("notifyStatus") or []]

    async def send_notification(self, notification: dict[str, Any]):
        """Send a COAR Notify message to the repository, as the other systems do.

        The server only takes the ones from an address of one of its services.
        """
        headers = {"Content-Type": "application/ld+json"}
        await self._request("POST", "ldn/inbox", json=notification, headers=headers)

    # Collections that copy their items from another repository through OAI-PMH

    async def get_harvest_formats(self) -> list[HarvestFormat]:
        """The metadata formats that the server understands from other repositories."""
        answer = (await self._request("GET", "api/config/harvestermetadata")).json()
        return [HarvestFormat(**config) for config in answer["configs"]]

    async def get_collection_harvest(self, collection: Ref) -> HarvestSettings:
        """Where a collection copies its items from, and how the last time went."""
        return await self._get(HarvestSettings, f"{COLLECTIONS}/{ref_id(collection)}/harvester")

    async def set_collection_harvest(
        self,
        collection: Ref,
        source: str,
        set_id: str = "all",
        metadata_format: Ref = "dc",
        harvest_type: HarvestType = HarvestType.METADATA_ONLY,
    ) -> HarvestSettings:
        """Make a collection copy its items from another repository.

        source is the address of its OAI-PMH server, such as ``https://demo.dspace.org/server/oai/request``, and set_id
        is one of its sets. The server checks them right away. It then copies by itself from time to time only if
        ``oai.harvester.autoStart`` is on. ``run_harvest`` does it now.
        """
        settings = HarvestSettings(
            harvest_type=harvest_type,
            oai_source=source,
            oai_set_id=set_id,
            metadata_config_id=metadata_format if isinstance(metadata_format, str) else metadata_format.id,
        )
        return await self._put(HarvestSettings, f"{COLLECTIONS}/{ref_id(collection)}/harvester", settings)

    async def unset_collection_harvest(self, collection: Ref):
        """Make a collection stop copying from another repository. The items that it has stay."""
        await self._request("PUT", f"{COLLECTIONS}/{ref_id(collection)}/harvester", json={"harvest_type": "NONE"})

    # DOI, on servers with a provider for them

    async def register_doi(self, item: Ref) -> Identifier:
        """Give an item a DOI, which the server registers later. ``get_item_identifiers`` tells how it is going."""
        response = await self._send_links("POST", "api/pid/identifiers", f"api/core/items/{ref_id(item)}", type="doi")
        return Identifier(**response.json())

    # Signposting: links that let machines find their way in a repository, https://signposting.org

    async def get_typed_links(self, item_or_bitstream: Ref) -> list[TypedLink]:
        """The links from an item or a file to its authors, files, metadata, license and permanent address."""
        answer = (await self._request("GET", f"signposting/links/{ref_id(item_or_bitstream)}")).json()
        return [TypedLink(**link) for link in answer]

    async def get_linkset(self, item: Ref) -> dict[str, Any]:
        """The links of an item and of each of its files together, in the format of RFC 9264."""
        return (await self._request("GET", f"signposting/linksets/{ref_id(item)}/json")).json()

    async def get_linkset_text(self, item: Ref) -> str:
        """The same as ``get_linkset``, in the format of the Link header."""
        return (await self._request("GET", f"signposting/linksets/{ref_id(item)}")).text

    async def get_description(self, item: Ref) -> str:
        """Describe an item in the format that the server is set up with, which is usually DataCite XML."""
        return (await self._request("GET", f"signposting/describedby/{ref_id(item)}")).text
