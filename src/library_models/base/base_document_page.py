"""Abstract document page model."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import List, Optional

from pathvalidate import sanitize_filename


class BaseDocumentPage(ABC):
    """Abstract representation of a single page within a document."""

    page_properties_download_url: Optional[str] = None

    def __init__(
        self, identifier: str, page_url: str, page_detail_url: str, index: int, output_dir: str = "output"
    ) -> None:
        """Initialize a page object for a single document page.

        Args:
            identifier: Unique identifier of the document page.
            page_url: URL used to fetch the page content.
            page_detail_url: The detail URL for the page.
            index: Zero-based position of the page within the document.
            output_dir: Directory used to store downloaded page artifacts.

        Returns:
            None: The page instance is created in memory.
        """
        self.identifier = identifier
        self.page_url = page_url
        self.page_detail_url = page_detail_url
        self.index = index
        self.output_dir = Path(output_dir)
        self.images_subfolder: Optional[str] = None

    @property
    def output_base(self) -> Path:
        """Return the page output path with a cross-platform filename and unchanged directory.

        Args:
            None: This property does not accept arguments.

        Returns:
            Path: The page-specific base output path; inside ``images_subfolder`` when it is set.
        """
        filename = sanitize_filename(f"page_{self.index:03d}_{self.identifier}".replace(":", "_"), platform="universal")
        images_dir = self.output_dir / self.images_subfolder if self.images_subfolder else self.output_dir
        return images_dir / filename[:64]

    def get_page_download_url(self, page_id: str) -> str:
        """Return the download URL for a given page UUID.

        Args:
            page_id: UUID of the page to be downloaded.

        Returns:
            str: The download URL for the specified page.
        """
        return BaseDocumentPage.page_properties_download_url.format(page_uuid=page_id)

    @abstractmethod
    def download(
        self,
        dezoomify_path: str = "dezoomify-rs",
        dezoomify_args: Optional[List[str]] = None,
        allow_insecure: bool = False,
        *,
        download_delay_min: int = 1,
        download_delay_max: int = 10,
    ) -> bool:
        """Download the current page using its supported image method.

        Args:
            dezoomify_path: Path or command name of the dezoomify executable.
            dezoomify_args: Optional additional command-line arguments.
            allow_insecure: Whether certificate validation is disabled for the download.
            download_delay_min: Minimum integer seconds before attempting the page.
            download_delay_max: Maximum integer seconds before attempting the page.

        Returns:
            bool: True when the page download succeeds, otherwise False.
        """
