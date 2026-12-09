"""Concrete document page model."""

from __future__ import annotations

import logging
from typing import List, Optional

from src.library_models.kramerius.kramerius_document_page import KrameriusDocumentPage
from src.services.download_service import DownloadService

logger = logging.getLogger(__name__)


class DSMODocumentPage(KrameriusDocumentPage):
    """Concrete page object containing page metadata and output configuration."""

    page_properties_download_url = "{page_detail_url}search/zoomify/{page_uuid}/ImageProperties.xml"

    def get_page_download_url(self, page_id: str) -> str:
        """Return the download URL for a given page UUID.

        Args:
            page_id: UUID of the page to be downloaded.

        Returns:
            str: The download URL for the specified page.
        """
        result = DSMODocumentPage.page_properties_download_url.format(
            page_detail_url=self.page_detail_url, page_uuid=page_id
        )
        logger.debug("Download URL for page %s: %s", page_id, result)
        return result

    def download(
        self,
        dezoomify_path: str = "dezoomify-rs",
        dezoomify_args: Optional[List[str]] = None,
        allow_insecure: bool = False,
        *,
        download_delay_min: int = 1,
        download_delay_max: int = 10,
    ) -> bool:
        """Download the current page using the dezoomify image pipeline.

        Args:
            dezoomify_path: Path or command name of the dezoomify executable.
            dezoomify_args: Optional additional command-line arguments.
            allow_insecure: Whether certificate validation is disabled for the download.
            download_delay_min: Minimum integer seconds before attempting the page.
            download_delay_max: Maximum integer seconds before attempting the page.

        Returns:
            bool: True when the page download succeeds, otherwise False.
        """
        return bool(
            DownloadService.retrieve_dezoomified_image(
                self.get_page_download_url(self.identifier),
                str(self.output_base),
                dezoomify_path,
                dezoomify_args or [],
                allow_insecure,
                document_url=self.page_url,
                download_delay_min=download_delay_min,
                download_delay_max=download_delay_max,
            )
        )
