"""REST-only discovery and MODS metadata for Kramerius 7."""

import logging
import re
from typing import Any
from urllib.parse import urlparse
from xml.etree import ElementTree

from src.helper_services.base_getter import BaseGetterMethod, MetadataSearch, PageSearch
from src.services.http_service import HttpService

logger = logging.getLogger(__name__)
MODS_NAMESPACE = {"mods": "http://www.loc.gov/mods/v3"}  # NOSONAR(S5332) XML namespace identifier, not a request URL.


class Kramerius7RestApiGetterMethod(BaseGetterMethod):
    """Discover directly attached pages and the document's primary MODS title."""

    PAGE_BATCH_SIZE = 4000

    def __init__(self, instance_params: dict[str, Any]) -> None:
        super().__init__(instance_params)
        self.base_api_url: str = instance_params["base_api_url"].rstrip("/") + "/"
        self.identifier_pattern = instance_params["identifier_pattern"]
        self._metadata: dict[str, str] = {}
        self._metadata_pid: str | None = None

    def _get_document_identifier(self, document_url: str) -> str:
        match = re.search(self.identifier_pattern, urlparse(document_url).path)
        if match is None:
            raise ValueError(f"No document identifier found in {document_url}")
        return match.group(1)

    def get_pages(self, document_url: str, search_parameter: PageSearch) -> list[str]:
        """Fetch all directly attached pages in repository order."""
        pid = self._get_document_identifier(document_url)
        pages: list[tuple[int, str]] = []
        start = 0
        while True:
            with HttpService.get(
                self.base_api_url + "search",
                document_url,
                self.allow_insecure,
                params={
                    "q": f'own_parent.pid:"{pid}" AND model:page',
                    "fl": "pid,rels_ext_index.sort",
                    "sort": "rels_ext_index.sort asc,pid asc",
                    "rows": self.PAGE_BATCH_SIZE,
                    "start": start,
                    "wt": "json",
                },
            ) as response:
                try:
                    result = response.json()["response"]
                    entries = result["docs"]
                    total = result["numFound"]
                except (ValueError, KeyError, TypeError) as error:
                    raise ValueError(f"Invalid REST page data for {document_url}") from error
            if not isinstance(entries, list) or not isinstance(total, int) or isinstance(total, bool) or total < 0:
                raise ValueError(f"Invalid REST page data for {document_url}")
            for entry in entries:
                if (
                    not isinstance(entry, dict)
                    or not isinstance(entry.get("pid"), str)
                    or not entry["pid"]
                    or not isinstance(entry.get("rels_ext_index.sort"), int)
                    or isinstance(entry.get("rels_ext_index.sort"), bool)
                ):
                    raise ValueError(f"Invalid REST page identifier or order for {document_url}")
                pages.append((entry["rels_ext_index.sort"], entry["pid"]))
            start += len(entries)
            if start >= total:
                break
            if not entries:
                raise ValueError(f"Incomplete REST page data for {document_url}")
        return [page_id for _, page_id in sorted(pages)]

    def _get_metadata(self, document_url: str, field: str) -> str:
        pid = self._get_document_identifier(document_url)
        if self._metadata_pid != pid:
            self._metadata_pid = pid
            self._metadata = {}
            try:
                with HttpService.get(
                    f"{self.base_api_url}items/{pid}/metadata/mods", document_url, self.allow_insecure
                ) as response:
                    root = ElementTree.fromstring(response.content)
                document = (
                    root if root.tag == f"{{{MODS_NAMESPACE['mods']}}}mods" else root.find("mods:mods", MODS_NAMESPACE)
                )
                if document is None:
                    raise ValueError("MODS response contains no document")
                titles = document.findall("mods:titleInfo", MODS_NAMESPACE)
                primary = next((title for title in titles if title.get("usage") == "primary"), None)
                if primary is None:
                    primary = next((title for title in titles if not title.get("type")), None)
                if primary is not None:
                    for name in ("title", "subTitle"):
                        self._metadata[name] = (primary.findtext(f"mods:{name}", "", MODS_NAMESPACE)).strip()
            except (ValueError, ElementTree.ParseError) as error:
                logger.warning("Could not retrieve MODS metadata for %s: %s", document_url, error)
        return self._metadata.get(field, "")

    def get_title(self, document_url: str, search_parameter: MetadataSearch) -> str:
        """Return the document's primary title."""
        return self._get_metadata(document_url, "title")

    def get_subtitle(self, document_url: str, search_parameter: MetadataSearch) -> str:
        """Return the document's primary subtitle."""
        return self._get_metadata(document_url, "subTitle")

    def get_part_title(self, document_url: str, search_parameter: MetadataSearch) -> str:
        """Preserve the Kramerius 5 title duplication."""
        return self.get_title(document_url, search_parameter)

    def get_part_subtitle(self, document_url: str, search_parameter: MetadataSearch) -> str:
        """Preserve the Kramerius 5 subtitle duplication."""
        return self.get_subtitle(document_url, search_parameter)
