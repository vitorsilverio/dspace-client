# Made from dspace/orcid.py by scripts/make_async.py. Change that file instead of this one

from collections.abc import Iterable

from dspace._async._http import AsyncDSpaceHttp
from dspace._http import Ref
from dspace._http import ref_id
from dspace.access import PROFILES
from dspace.dspace_objects import DSpaceResponsePage
from dspace.dspace_objects import MetadataPatch
from dspace.dspace_objects import OrcidHistoryEntry
from dspace.dspace_objects import OrcidMode
from dspace.dspace_objects import OrcidProfileData
from dspace.dspace_objects import OrcidQueueEntry
from dspace.dspace_objects import PatchOperation
from dspace.dspace_objects import ResearcherProfile
from dspace.orcid import HISTORY
from dspace.orcid import QUEUE


class AsyncOrcidMixin(AsyncDSpaceHttp):
    """Profiles in ORCID, on servers with ``orcid.synchronization-enabled``.

    Only the owner of a profile can see and send what is waiting for ORCID, not even an administrator.
    """

    async def connect_orcid(self, eperson: Ref, code: str) -> ResearcherProfile:
        """Connect the profile of a user with their ORCID record.

        code is the authorization code that ORCID gives after the user agrees on its site.
        """
        patch = MetadataPatch(op=PatchOperation.ADD, path="/orcid", value=code)
        return await self._patch(ResearcherProfile, f"{PROFILES}/{ref_id(eperson)}", [patch])

    async def disconnect_orcid(self, eperson: Ref) -> ResearcherProfile:
        """Disconnect the profile of a user from ORCID. What was already sent stays there."""
        patch = MetadataPatch(op=PatchOperation.REMOVE, path="/orcid")
        return await self._patch(ResearcherProfile, f"{PROFILES}/{ref_id(eperson)}", [patch])

    async def set_orcid_preferences(
        self,
        eperson: Ref,
        mode: OrcidMode | None = None,
        publications: bool | None = None,
        fundings: bool | None = None,
        profile: Iterable[OrcidProfileData] | None = None,
    ) -> ResearcherProfile:
        """Choose what goes to ORCID, and whether the server sends it by itself. What is None stays as it is.

        publications and fundings are the ones related to the person of the profile.
        """
        values = {
            "mode": mode,
            "publications": None if publications is None else "ALL" if publications else "DISABLED",
            "fundings": None if fundings is None else "ALL" if fundings else "DISABLED",
            "profile": None if profile is None else ",".join(profile),
        }
        patches = [
            MetadataPatch(op=PatchOperation.REPLACE, path=f"/orcid/{name}", value=value)
            for name, value in values.items()
            if value is not None
        ]
        return await self._patch(ResearcherProfile, f"{PROFILES}/{ref_id(eperson)}", patches)

    async def get_orcid_queue(self, profile_item: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """What is waiting to go to ORCID from a profile, given by its item. See ``get_profile_item``."""
        return await self._get_page(f"{QUEUE}/search/findByProfileItem", page, size, profileItemId=ref_id(profile_item))

    async def get_orcid_queue_entry(self, entry: Ref) -> OrcidQueueEntry:
        """Get something that is waiting to go to ORCID by its id."""
        return await self._get(OrcidQueueEntry, f"{QUEUE}/{ref_id(entry)}")

    async def delete_orcid_queue_entry(self, entry: Ref):
        """Take something out of the queue without sending it. It comes back when the item changes again."""
        await self._request("DELETE", f"{QUEUE}/{ref_id(entry)}")

    async def send_to_orcid(self, entry: Ref, force_addition: bool = False) -> OrcidHistoryEntry:
        """Send something in the queue to ORCID now.

        When ORCID refuses it, there is no exception: ``successful`` is False in the answer. force_addition creates a
        new record there, even when an earlier one could be updated.
        """
        response = await self._send_links(
            "POST", HISTORY, f"{QUEUE}/{ref_id(entry)}", forceAddition=force_addition or None
        )
        return OrcidHistoryEntry(**response.json())

    async def get_orcid_history_entry(self, entry: Ref) -> OrcidHistoryEntry:
        """Get what came out of sending something to ORCID by its id."""
        return await self._get(OrcidHistoryEntry, f"{HISTORY}/{ref_id(entry)}")
