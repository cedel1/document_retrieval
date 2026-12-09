"""Library definition for DSMO."""

from src.library_models.dsmo.dsmo_document_factory import DSMODocumentFactory
from src.library_models.kramerius.kramerius_library import KrameriusLibrary
from src.servers.kramerius_5_server import Kramerius5ServerType


class DSMOLibrary(KrameriusLibrary):
    """DSMO installation-specific endpoints and models."""

    BASE_URL = "https://digitalnistudovna.army.cz/"
    BASE_LIBRARY_API_URL = "https://digitalnistudovna.mo.gov.cz/search/api/v5.0/"

    library_name = "Library_DSMO"
    server_urls = ["https://www.digitalniknihovna.cz/dsmo/", BASE_URL]
    server_type = Kramerius5ServerType
    document_factory = DSMODocumentFactory
    page_detail_url = BASE_URL
    base_api_url = BASE_LIBRARY_API_URL
