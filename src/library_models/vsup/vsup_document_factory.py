"""Factory for VSUP document models."""

from src.library_models.kramerius.kramerius_document_factory import KrameriusDocumentFactory
from src.library_models.vsup.vsup_document import VSUPDocument
from src.library_models.vsup.vsup_document_page import VSUPDocumentPage
from src.library_models.vsup.vsup_document_page_factory import VSUPDocumentPageFactory


class VSUPDocumentFactory(KrameriusDocumentFactory):
    """Construct VSUP documents using shared Kramerius conventions."""

    document_type = VSUPDocument
    page_type = VSUPDocumentPage
    page_factory = VSUPDocumentPageFactory
