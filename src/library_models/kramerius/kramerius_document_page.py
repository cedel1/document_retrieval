"""Common page URL handling for Kramerius libraries."""

from abc import ABC
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from src.library_models.base.base_document_page import BaseDocumentPage


class KrameriusDocumentPage(BaseDocumentPage, ABC):
    """A Kramerius page addressed by a document URL and page query parameter."""

    @staticmethod
    def get_page_url(page_id: str, document_url: str) -> str:
        """Replace an existing page selection while preserving other URL parameters."""
        parts = urlsplit(document_url)
        query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True) if key != "page"]
        query.append(("page", page_id))
        return urlunsplit(parts._replace(query=urlencode(query, safe=":")))
