# Made from dspace/quality.py by scripts/make_async.py. Change that file instead of this one

from dspace._async._http import AsyncDSpaceHttp
from dspace._http import Ref
from dspace._http import ref_id
from dspace.dspace_objects import CorrectionType
from dspace.dspace_objects import DSpaceItem
from dspace.dspace_objects import DSpaceResponsePage
from dspace.dspace_objects import MetadataPatch
from dspace.dspace_objects import PatchOperation
from dspace.dspace_objects import QualityEvent
from dspace.dspace_objects import QualityEventStatus
from dspace.dspace_objects import QualitySource
from dspace.dspace_objects import QualityTopic
from dspace.dspace_objects import Suggestion
from dspace.dspace_objects import SuggestionSource
from dspace.dspace_objects import SuggestionTarget
from dspace.dspace_objects import WorkspaceItem
from dspace.exceptions import DSpaceApiError
from dspace.quality import CORRECTION_TYPES
from dspace.quality import QUALITY_EVENTS
from dspace.quality import QUALITY_SOURCES
from dspace.quality import QUALITY_TOPICS
from dspace.quality import SUGGESTION_SOURCES
from dspace.quality import SUGGESTION_TARGETS
from dspace.quality import SUGGESTIONS
from dspace.submission import SUBMISSIONS


class AsyncQualityMixin(AsyncDSpaceHttp):
    """Quality assurance, corrections and suggestions. Needs DSpace 8 or later."""

    # Quality assurance, on servers with ``qaevents.enabled``. The events of a source are grouped in topics

    async def get_quality_sources(self, item: Ref | None = None, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Who says that something could be better, in the whole repository or only in an item."""
        if item is None:
            return await self._get_page(QUALITY_SOURCES, page, size)
        return await self._get_page(f"{QUALITY_SOURCES}/search/byTarget", page, size, target=ref_id(item))

    async def get_quality_source(self, source: Ref) -> QualitySource:
        """Get a quality assurance source by its id, such as openaire."""
        return await self._get(QualitySource, f"{QUALITY_SOURCES}/{ref_id(source)}")

    async def get_quality_topics(
        self, source: str, item: Ref | None = None, page: int = 0, size: int = 20
    ) -> DSpaceResponsePage:
        """The kinds of events of a source, such as openaire, in the whole repository or only about an item."""
        if item is None:
            return await self._get_page(f"{QUALITY_TOPICS}/search/bySource", page, size, source=source)
        return await self._get_page(f"{QUALITY_TOPICS}/search/byTarget", page, size, source=source, target=ref_id(item))

    async def get_quality_topic(self, topic: Ref) -> QualityTopic:
        """Get a topic by its id, such as ``openaire:ENRICH!MISSING!ABSTRACT``."""
        return await self._get(QualityTopic, f"{QUALITY_TOPICS}/{ref_id(topic)}")

    async def get_quality_events(self, topic: QualityTopic | str, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The events of a topic that wait for a decision, from the most to the least sure.

        They are only about one item when the topic came from ``get_quality_topics`` with an item.
        """
        topic_id = topic if isinstance(topic, str) else topic.id
        return await self._get_page(f"{QUALITY_EVENTS}/search/findByTopic", page, size, topic=topic_id)

    async def get_quality_event(self, event: Ref) -> QualityEvent:
        """Get a quality assurance event by its id."""
        return await self._get(QualityEvent, f"{QUALITY_EVENTS}/{ref_id(event)}")

    async def get_quality_event_item(self, event: Ref) -> DSpaceItem | None:
        """The item that an event is about."""
        return await self._get_optional(DSpaceItem, f"{QUALITY_EVENTS}/{ref_id(event)}/target")

    async def get_quality_event_related_item(self, event: Ref) -> DSpaceItem | None:
        """The other item in an event, such as the project of a publication, or None when there is none yet."""
        return await self._get_optional(DSpaceItem, f"{QUALITY_EVENTS}/{ref_id(event)}/related")

    async def set_quality_event_related_item(self, event: Ref, item: Ref):
        """Say which item is the other one in an event. It fails when there is already one."""
        try:
            await self._request("POST", f"{QUALITY_EVENTS}/{ref_id(event)}/related", params={"item": ref_id(item)})
        except DSpaceApiError as error:
            # DSpace 10 saves it, and then fails to answer
            if error.dspace_error.status != 500 or await self.get_quality_event_related_item(event) is None:
                raise

    async def unset_quality_event_related_item(self, event: Ref):
        """Take the other item out of an event."""
        await self._request("DELETE", f"{QUALITY_EVENTS}/{ref_id(event)}/related")

    async def decide_quality_event(self, event: Ref, status: QualityEventStatus) -> QualityEvent:
        """Accept, reject or discard an event. Accepting it changes the item, such as by adding the abstract."""
        patch = MetadataPatch(op=PatchOperation.REPLACE, path="/status", value=status)
        return await self._patch(QualityEvent, f"{QUALITY_EVENTS}/{ref_id(event)}", [patch])

    # Requests for corrections, which become quality assurance events of the source DSpaceUsers

    async def get_correction_types(self, item: Ref | None = None, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """What can be asked about items, or only what the current user can ask about one item."""
        if item is None:
            return await self._get_page(CORRECTION_TYPES, page, size)
        return await self._get_page(f"{CORRECTION_TYPES}/search/findByItem", page, size, uuid=ref_id(item))

    async def find_correction_type(self, topic: str) -> CorrectionType | None:
        """The correction type of the events in a topic, such as REQUEST/WITHDRAWN. This is not in the REST Contract."""
        return await self._get_optional(CorrectionType, f"{CORRECTION_TYPES}/search/findByTopic", topic=topic)

    async def get_correction_type(self, correction_type: Ref) -> CorrectionType:
        """Get a correction type by its id, such as request-withdrawn."""
        return await self._get(CorrectionType, f"{CORRECTION_TYPES}/{ref_id(correction_type)}")

    async def request_correction(
        self, item: Ref, correction_type: Ref, reason: str, related_item: Ref | None = None
    ) -> QualityEvent:
        """Ask the managers to do something with an item, such as request-withdrawn or request-reinstate.

        The server only accepts administrators and the group in its setting ``qaevents.withdraw-reinstate.group``.
        """
        return await self._post(
            QualityEvent,
            QUALITY_EVENTS,
            {"reason": reason},
            correctionType=ref_id(correction_type),
            target=ref_id(item),
            related=None if related_item is None else ref_id(related_item),
        )

    async def delete_correction_request(self, event: Ref):
        """Take back a request for a correction."""
        await self._request("DELETE", f"{QUALITY_EVENTS}/{ref_id(event)}")

    # Publications in other services that may belong to people who have an item in the repository

    async def get_suggestion_sources(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The services where the server looks for publications. Only administrators can see them."""
        return await self._get_page(SUGGESTION_SOURCES, page, size)

    async def get_suggestion_source(self, source: Ref) -> SuggestionSource:
        """Get a suggestion source by its id, such as openaire."""
        return await self._get(SuggestionSource, f"{SUGGESTION_SOURCES}/{ref_id(source)}")

    async def get_suggestion_targets(self, source: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The people with suggestions from a source. Only administrators can see them."""
        return await self._get_page(f"{SUGGESTION_TARGETS}/search/findBySource", page, size, source=ref_id(source))

    async def find_suggestion_targets(self, person: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """How many suggestions each source has for a person, given by their item."""
        return await self._get_page(f"{SUGGESTION_TARGETS}/search/findByTarget", page, size, target=ref_id(person))

    async def get_suggestion_target(self, target: Ref) -> SuggestionTarget:
        """Get a suggestion target by its id, which is a source and the uuid of the item of a person."""
        return await self._get(SuggestionTarget, f"{SUGGESTION_TARGETS}/{ref_id(target)}")

    async def get_suggestion_target_item(self, target: Ref) -> DSpaceItem:
        """The item of the person that the suggestions are for."""
        return await self._get(DSpaceItem, f"{SUGGESTION_TARGETS}/{ref_id(target)}/target")

    async def get_suggestions(
        self, person: Ref, source: Ref, page: int = 0, size: int = 20, best_first: bool = True
    ) -> DSpaceResponsePage:
        """The publications that a source found for a person, given by their item."""
        return await self._get_page(
            f"{SUGGESTIONS}/search/findByTargetAndSource",
            page,
            size,
            sort="trust,DESC" if best_first else "trust,ASC",
            target=ref_id(person),
            source=ref_id(source),
        )

    async def get_suggestion(self, suggestion: Ref) -> Suggestion:
        """Get a suggestion by its id."""
        return await self._get(Suggestion, f"{SUGGESTIONS}/{ref_id(suggestion)}")

    async def accept_suggestion(self, suggestion: Suggestion, collection: Ref) -> WorkspaceItem:
        """Start a submission from a suggestion, which is then no longer suggested."""
        response = await self._send_links(
            "POST", SUBMISSIONS, suggestion.externalSourceUri, owningCollection=ref_id(collection)
        )
        return WorkspaceItem(**response.json())

    async def discard_suggestion(self, suggestion: Ref):
        """Say that a publication does not belong to the person. The server doesn't suggest it again."""
        await self._request("DELETE", f"{SUGGESTIONS}/{ref_id(suggestion)}")
