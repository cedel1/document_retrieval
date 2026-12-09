"""Factory for DSMO document models."""

from src.library_models.dsmo.dsmo_document import DSMODocument
from src.library_models.dsmo.dsmo_document_page import DSMODocumentPage
from src.library_models.dsmo.dsmo_document_page_factory import DSMODocumentPageFactory
from src.library_models.kramerius.kramerius_document_factory import KrameriusDocumentFactory


class DSMODocumentFactory(KrameriusDocumentFactory):
    """Create DSMO documents and pages using shared Kramerius conventions."""

    document_type = DSMODocument
    page_type = DSMODocumentPage
    page_factory = DSMODocumentPageFactory
