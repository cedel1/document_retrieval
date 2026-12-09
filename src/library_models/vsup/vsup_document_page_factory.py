"""Factory for VSUP page models."""

from src.library_models.vsup.vsup_document_page import VSUPDocumentPage
from src.library_models.base.base_document_page_factory import BaseDocumentPageFactory


# pylint: disable-next=too-few-public-methods
class VSUPDocumentPageFactory(BaseDocumentPageFactory):
    """Construct pages belonging to VSUP documents."""

    @staticmethod
    def from_uuid(
        page_uuid: str, page_url: str, page_detail_url: str, index: int, output_dir: str = "output"
    ) -> VSUPDocumentPage:
        """Create a VSUP page with its output position and installation endpoint."""
        return VSUPDocumentPage(page_uuid, page_url, page_detail_url, index, output_dir)
