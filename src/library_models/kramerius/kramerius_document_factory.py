"""Shared construction of Kramerius document models."""

from __future__ import annotations

import re
import urllib.parse
from pathlib import Path
from typing import Callable, Optional, Sequence

from pathvalidate import sanitize_filepath, sanitize_filename

from src.library_models.base.base_document import BaseDocument
from src.library_models.base.base_document_factory import BaseDocumentFactory
from src.library_models.base.base_library import BaseLibrary
from src.library_models.base.base_document_page_factory import BaseDocumentPageFactory
from src.library_models.kramerius.kramerius_document_page import KrameriusDocumentPage
from src.servers.base_server import BaseServerType


class KrameriusDocumentFactory(BaseDocumentFactory):
    """Build library-specific documents using shared Kramerius conventions."""

    document_type: type[BaseDocument]
    page_type: type[KrameriusDocumentPage]
    page_factory: type[BaseDocumentPageFactory]

    @staticmethod
    def _get_optional_metadata(getter: Callable[[str], str], source_url: str) -> str:
        """Return metadata, or an empty string when the getter raises ValueError."""
        try:
            return getter(source_url)
        except ValueError:
            return ""

    @staticmethod
    def _extract_document_uuid_from_url(source_url: str, library: BaseLibrary) -> str:
        """Return the document UUID from a source URL or raise if it is missing.

        Args:
            source_url: URL to parse for the document UUID.
            library: The library instance that the document belongs to.

        Returns:
            str: string with  document UUID.

        Raises:
            ValueError: If the URL does not contain a document UUID.
        """
        path_match = re.search(
            library.server_type.document_identifier_url_pattern, urllib.parse.urlparse(source_url).path
        )
        document_uuid = path_match.group(1) if path_match else None

        if not document_uuid:
            raise ValueError(f"Could not extract document UUID from URL: {source_url}")
        return document_uuid

    @staticmethod
    def _create_document_path(output_dir: str, document_uuid: str, document_title: str = "") -> str:
        """Create the output directory path for a Kramerius document.

        Args:
            output_dir: Base output directory.
            document_uuid: UUID of the document.
            document_title: Optional title of the document.

        Returns:
            str: Sanitized filesystem path for the document output directory.
        """
        document_output_dir = sanitize_filename(
            document_uuid.replace(":", "_") + ("_" if (document_uuid and document_title) else "") + document_title
        )[:255]
        return (
            str(Path(sanitize_filepath(output_dir + "/" + document_output_dir)))
            if document_output_dir
            else str(Path(sanitize_filepath(output_dir)))
        )

    @classmethod
    # pylint: disable-next=too-many-arguments, too-many-positional-arguments
    def from_identifier(
        cls,
        document_uuid: str,
        source_url: str,
        title: str,
        subtitle: str,
        part_title: str,
        part_subtitle: str,
        page_detail_url: str,
        output_dir: str = "output",
        page_uuids: Optional[Sequence[str]] = None,
    ) -> BaseDocument:
        """Construct a document from a document UUID and optional page UUIDs.

        This builds page model objects for each page UUID and returns a
        fully initialized library-specific document instance.

        Args:
            document_uuid: The UUID of the document to construct.
            source_url: The original document URL; used to generate per-page URLs.
            title: The title of the document.
            subtitle: The subtitle of the document.
            part_title: The title of the document part.
            part_subtitle: The subtitle of the document part.
            page_detail_url: The detail URL for the document.
            output_dir: Directory where the document and page outputs should be
                written.
            page_uuids: Optional iterable of page UUIDs to include. If omitted,
                an empty document (no pages) will be returned — discovery is
                performed by from_url when needed.

        Returns:
            A document instance containing page model objects matching the
            provided page UUIDs.
        """
        document_output_dir = cls._create_document_path(output_dir, document_uuid, title)
        pages = []
        for index, page_uuid in enumerate(page_uuids or [], 1):
            pages.append(
                cls.page_factory.from_uuid(
                    page_uuid,
                    cls.page_type.get_page_url(page_uuid, source_url),
                    page_detail_url,
                    index,
                    document_output_dir,
                )
            )
        return cls.document_type(
            document_uuid,
            source_url=source_url,
            title=title,
            subtitle=subtitle,
            part_title=part_title,
            part_subtitle=part_subtitle,
            output_dir=document_output_dir,
            pages=pages,
        )

    @classmethod
    # pylint: disable-next=too-many-arguments, too-many-positional-arguments
    def from_url(
        cls,
        library: BaseLibrary,
        server_instance: BaseServerType,
        source_url: str,
        page_detail_url: str,
        output_dir: str = "output",
        page_uuids: Optional[Sequence[str]] = None,
    ) -> BaseDocument:
        """Create a document from a source URL, discovering pages if needed.

        This convenience method extracts the document UUID from the provided
        source URL and, unless page_uuids are supplied, asks the server for page
        UUIDs. It then delegates to from_identifier.

        Args:
            library: The library instance that the document belongs to.
            server_instance: The server instance that should be used for document retrieval.
            source_url: The full URL that identifies the document.
            page_detail_url: The detail URL for the document.
            output_dir: Directory where outputs will be written.
            page_uuids: Optional sequence of page UUIDs to use instead of
                performing discovery.

        Returns:
            A document instance built from the URL and its pages.
        """
        document_uuid = cls._extract_document_uuid_from_url(source_url, library)
        if page_uuids is None:
            page_uuids = server_instance.get_document_pages(source_url)

        title = cls._get_optional_metadata(server_instance.get_document_title, source_url)
        subtitle = cls._get_optional_metadata(server_instance.get_document_subtitle, source_url)
        part_title = cls._get_optional_metadata(server_instance.get_document_part_title, source_url)
        part_subtitle = cls._get_optional_metadata(server_instance.get_document_part_subtitle, source_url)

        return cls.from_identifier(
            document_uuid,
            source_url,
            title,
            subtitle,
            part_title,
            part_subtitle,
            page_detail_url,
            output_dir=output_dir,
            page_uuids=page_uuids,
        )
