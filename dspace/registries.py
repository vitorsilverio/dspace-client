"""The file formats and metadata fields that the repository knows."""

from dspace._http import DSpaceHttp
from dspace._http import Ref
from dspace._http import ref_id
from dspace.dspace_objects import DSpaceBitstreamFormat
from dspace.dspace_objects import DSpaceMetadataField
from dspace.dspace_objects import DSpaceMetadataSchema
from dspace.dspace_objects import DSpaceResponsePage

FORMATS = "api/core/bitstreamformats"
SCHEMAS = "api/core/metadataschemas"
FIELDS = "api/core/metadatafields"


class RegistriesMixin(DSpaceHttp):
    # Bitstream formats

    """Bitstream formats, metadata schemas and metadata fields."""

    def get_bitstream_formats(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The file formats that the repository recognizes."""
        return self._get_page(FORMATS, page, size)

    def get_bitstream_format_by_id(self, bitstream_format: Ref) -> DSpaceBitstreamFormat:
        """Get a format by its id."""
        return self._get(DSpaceBitstreamFormat, f"{FORMATS}/{ref_id(bitstream_format)}")

    def create_bitstream_format(self, bitstream_format: DSpaceBitstreamFormat) -> DSpaceBitstreamFormat:
        """Add a format, so that files with its extensions are recognized."""
        return self._post(DSpaceBitstreamFormat, FORMATS, bitstream_format)

    def update_bitstream_format(self, bitstream_format: DSpaceBitstreamFormat) -> DSpaceBitstreamFormat:
        """Save the changes made to a format that came from the server."""
        return self._put(DSpaceBitstreamFormat, f"{FORMATS}/{ref_id(bitstream_format)}", bitstream_format)

    def delete_bitstream_format(self, bitstream_format: Ref):
        """Delete a format. Its files go back to the unknown format."""
        self._request("DELETE", f"{FORMATS}/{ref_id(bitstream_format)}")

    # Metadata schemas

    def get_metadata_schemas(self, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """The metadata schemas, such as dc and dcterms."""
        return self._get_page(SCHEMAS, page, size)

    def get_metadata_schema(self, schema: Ref) -> DSpaceMetadataSchema:
        """Get a schema by its id."""
        return self._get(DSpaceMetadataSchema, f"{SCHEMAS}/{ref_id(schema)}")

    def create_metadata_schema(self, prefix: str, namespace: str) -> DSpaceMetadataSchema:
        """Create a schema. The prefix is what comes before the first dot in the name of its fields."""
        return self._post(DSpaceMetadataSchema, SCHEMAS, DSpaceMetadataSchema(prefix=prefix, namespace=namespace))

    def update_metadata_schema(self, schema: DSpaceMetadataSchema) -> DSpaceMetadataSchema:
        """Save a schema that came from the server. Only its namespace can change."""
        return self._put(DSpaceMetadataSchema, f"{SCHEMAS}/{ref_id(schema)}", schema)

    def delete_metadata_schema(self, schema: Ref):
        """Delete a schema."""
        self._request("DELETE", f"{SCHEMAS}/{ref_id(schema)}")

    # Metadata fields

    def get_metadata_fields(self, schema: str | None = None, page: int = 0, size: int = 20) -> DSpaceResponsePage:
        """Every field, or the ones of a schema, given by its prefix, such as "dc"."""
        path = FIELDS if schema is None else f"{FIELDS}/search/bySchema"
        return self._get_page(path, page, size, schema=schema)

    def find_metadata_fields(
        self,
        query: str | None = None,
        schema: str | None = None,
        element: str | None = None,
        qualifier: str | None = None,
        exact_name: str | None = None,
        page: int = 0,
        size: int = 20,
    ) -> DSpaceResponsePage:
        """Find fields by the start of their name (query), by their parts, or by their full name (exact_name)."""
        return self._get_page(
            f"{FIELDS}/search/byFieldName",
            page,
            size,
            query=query,
            schema=schema,
            element=element,
            qualifier=qualifier,
            exactName=exact_name,
        )

    def get_metadata_field(self, field: Ref) -> DSpaceMetadataField:
        """Get a field by its id."""
        return self._get(DSpaceMetadataField, f"{FIELDS}/{ref_id(field)}")

    def get_metadata_field_schema(self, field: Ref) -> DSpaceMetadataSchema:
        """The schema that a field belongs to."""
        return self._get(DSpaceMetadataSchema, f"{FIELDS}/{ref_id(field)}/schema")

    def create_metadata_field(
        self, schema: Ref, element: str, qualifier: str | None = None, scope_note: str | None = None
    ) -> DSpaceMetadataField:
        """Create a field, such as dc.contributor.author, where contributor is the element and author the qualifier."""
        field = DSpaceMetadataField(element=element, qualifier=qualifier, scopeNote=scope_note)
        return self._post(DSpaceMetadataField, FIELDS, field, schemaId=ref_id(schema))

    def update_metadata_field(self, field: DSpaceMetadataField) -> DSpaceMetadataField:
        """Save a field that came from the server. Only its scope note can change."""
        # The server doesn't take the prefix, which is of the schema
        return self._put(DSpaceMetadataField, f"{FIELDS}/{ref_id(field)}", field.model_copy(update={"prefix": None}))

    def delete_metadata_field(self, field: Ref):
        """Delete a field."""
        self._request("DELETE", f"{FIELDS}/{ref_id(field)}")
