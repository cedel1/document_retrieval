"""Library definition for VSUP / UMPRUM."""

from src.library_models.kramerius.kramerius_library import KrameriusLibrary
from src.library_models.vsup.vsup_document_factory import VSUPDocumentFactory
from src.servers.kramerius_7_server import Kramerius7ServerType


class VSUPLibrary(KrameriusLibrary):
    """VSUP installation-specific endpoints and models."""

    BASE_URL = "https://kramerius.umprum.cz/"
    BASE_LIBRARY_API_URL = "https://kramerius.umprum.cz/search/api/client/v7.0/"

    library_name = "Library_VSUP"
    server_urls = ["https://www.digitalniknihovna.cz/vsup/", BASE_URL]
    server_type = Kramerius7ServerType
    document_factory = VSUPDocumentFactory
    page_detail_url = BASE_LIBRARY_API_URL
    base_api_url = BASE_LIBRARY_API_URL
