# Made from dspace/vocabularies.py by scripts/make_async.py. Change that file instead of this one

from dspace._async._http import AsyncDSpaceHttp
from dspace._http import Ref
from dspace._http import ref_id
from dspace.dspace_objects import DSpaceResponsePage
from dspace.dspace_objects import ExternalSource
from dspace.dspace_objects import ExternalSourceEntry
from dspace.dspace_objects import Vocabulary
from dspace.dspace_objects import VocabularyEntry
from dspace.vocabularies import ENTRIES
from dspace.vocabularies import SOURCES
from dspace.vocabularies import VOCABULARIES


class AsyncVocabulariesMixin(AsyncDSpaceHttp):
    """Controlled vocabularies and external sources."""

    # Vocabularies

    async def get_vocabularies(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every list of values that the server has. Needs a login."""
        return await self._get_page(VOCABULARIES, page, size)

    async def get_vocabulary(self, name: Ref) -> Vocabulary:
        """Get a vocabulary by its name, such as srsc."""
        return await self._get(Vocabulary, f"{VOCABULARIES}/{ref_id(name)}")

    async def find_vocabulary(self, field: str, collection: Ref) -> Vocabulary | None:
        """The vocabulary for a metadata field in the submissions to a collection, or None. Needs a login."""
        path = f"{VOCABULARIES}/search/byMetadataAndCollection"
        return await self._get_optional(Vocabulary, path, metadata=field, collection=ref_id(collection))

    async def get_vocabulary_entries(
        self,
        vocabulary: Ref,
        text: str | None = None,
        exact: bool | None = None,
        entry_id: str | None = None,
        page: int = 0,
        size: int = 20,
    ) -> DSpaceResponsePage:
        """The values of a vocabulary that match a text, or exactly one of them by its id.

        Only a vocabulary that is ``scrollable`` can be read without a text or an id.
        """
        path = f"{VOCABULARIES}/{ref_id(vocabulary)}/entries"
        exact_text = None if exact is None else str(exact).lower()
        return await self._get_page(path, page, size, filter=text, exact=exact_text, entryID=entry_id)

    async def get_top_vocabulary_entries(self, vocabulary: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The first level of a vocabulary that is a tree."""
        return await self._get_page(f"{ENTRIES}/search/top", page, size, vocabulary=ref_id(vocabulary))

    async def get_vocabulary_entry(self, entry: Ref) -> VocabularyEntry:
        """Get a value of a tree by its id, such as srsc:SCB110."""
        return await self._get(VocabularyEntry, f"{ENTRIES}/{ref_id(entry)}")

    async def get_vocabulary_entry_children(self, entry: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The values below another one in a tree."""
        return await self._get_page(f"{ENTRIES}/{ref_id(entry)}/children", page, size)

    async def get_vocabulary_entry_parent(self, entry: Ref) -> VocabularyEntry | None:
        """The value above another one in a tree, or None at the first level."""
        return await self._get_optional(VocabularyEntry, f"{ENTRIES}/{ref_id(entry)}/parent")

    # External sources

    async def get_external_sources(
        self, entity_type: str | None = None, page: int = 0, size: int = 20
    ) -> DSpaceResponsePage:
        """The services that can be searched, optionally only for a kind of item, such as Person."""
        if entity_type is None:
            return await self._get_page(SOURCES, page, size)
        return await self._get_page(f"{SOURCES}/search/findByEntityType", page, size, entityType=entity_type)

    async def get_external_source(self, source: Ref) -> ExternalSource:
        """Get an external source by its name, such as orcid."""
        return await self._get(ExternalSource, f"{SOURCES}/{ref_id(source)}")

    async def get_external_source_entity_types(self, source: Ref, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The kinds of items that an external source has."""
        return await self._get_page(f"{SOURCES}/{ref_id(source)}/entityTypes", page, size)

    async def search_external_source(
        self, source: Ref, query: str, parent: str | None = None, page: int = 0, size: int = 20
    ) -> DSpaceResponsePage:
        """Search another service, such as ORCID or Crossref.

        ``create_submission_from_external_entry`` starts a submission from a result.
        """
        return await self._get_page(f"{SOURCES}/{ref_id(source)}/entries", page, size, query=query, parent=parent)

    async def get_external_source_entry(self, source: Ref, entry_id: str) -> ExternalSourceEntry:
        """Get something from an external source by its id there."""
        return await self._get(ExternalSourceEntry, f"{SOURCES}/{ref_id(source)}/entryValues/{ref_id(entry_id)}")
