"""Image-type routing for pages hosted by Kramerius 7."""

import logging
from typing import Optional

from src.helper_services.base_getter import CertificateValidationError
from src.library_models.kramerius.kramerius_document_page import KrameriusDocumentPage
from src.services.download_service import DownloadService, FULL_IMAGE_EXTENSIONS
from src.services.http_service import HttpService

logger = logging.getLogger(__name__)


class Kramerius7DocumentPage(KrameriusDocumentPage):
    """Download full image streams without requiring a dezoomify executable."""

    def get_page_download_url(self, page_id: str) -> str:
        """Return the v7 full-scan resource using the library's API endpoint."""
        return f"{self.page_detail_url.rstrip('/')}/items/{page_id}/image"

    def download(
        self,
        dezoomify_path: str = "dezoomify-rs",
        dezoomify_args: Optional[list[str]] = None,
        allow_insecure: bool = False,
        *,
        download_delay_min: int = 1,
        download_delay_max: int = 10,
    ) -> bool:
        """Inspect the page type before selecting a supported image downloader."""
        DownloadService.random_delay(download_delay_min, download_delay_max)
        info_url = f"{self.page_detail_url.rstrip('/')}/items/{self.identifier}/info/image"
        try:
            with HttpService.get(info_url, self.page_url, allow_insecure) as response:
                info = response.json()
            image_type = info.get("type") if isinstance(info, dict) else None
            if image_type == "tiles":
                return DownloadService.retrieve_dezoomified_image(
                    properties_download_url=(
                        f"{self.page_detail_url.rstrip('/')}/items/{self.identifier}/image/zoomify/ImageProperties.xml"
                    ),
                    output_base=str(self.output_base),
                    dezoomify_path=dezoomify_path,
                    dezoomify_args=dezoomify_args or [],
                    allow_insecure=allow_insecure,
                    document_url=self.page_url,
                    download_delay_min=0,
                    download_delay_max=0,
                )
            if not isinstance(image_type, str) or image_type not in FULL_IMAGE_EXTENSIONS:
                logger.warning("Unsupported image type %r at %s (page: %s)", image_type, info_url, self.page_url)
                return False
            return DownloadService.retrieve_image(
                self.get_page_download_url(self.identifier),
                str(self.output_base),
                image_type,
                allow_insecure,
                document_url=self.page_url,
            )
        except CertificateValidationError:
            return False
        except ValueError as error:
            logger.exception("Could not determine image type at %s: %s", info_url, error)
            return False
