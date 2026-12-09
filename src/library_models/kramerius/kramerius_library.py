"""Shared preprocessing for Kramerius library definitions."""

from pathlib import Path
from typing import Optional, Sequence

from src.library_models.base.base_document import BaseDocument
from src.library_models.base.base_library import BaseLibrary
from src.library_models.kramerius.kramerius_document_factory import KrameriusDocumentFactory
from src.servers.kramerius_base_server import KrameriusBaseServerType


class KrameriusLibrary(BaseLibrary):
    """A library supplying its endpoint and concrete document factory."""

    server_type: type[KrameriusBaseServerType]
    document_factory: type[KrameriusDocumentFactory]

    def preprocess_document_from_url(
        self,
        document_url: str,
        page_detail_url: str,
        output_dir: str = "output",
        page_uuids: Optional[Sequence[str]] = None,
        allow_insecure: bool = False,
    ) -> BaseDocument:
        """Create a library-specific document using an isolated server context."""
        output_path = str(Path(output_dir) / self.library_name)
        server_type = self.server_type
        if server_type is None:
            raise ValueError(f"No Kramerius server configured for {self.library_name}")
        with server_type(  # pylint: disable=not-callable
            allow_insecure=allow_insecure, base_api_url=self.base_api_url
        ) as server:
            return self.document_factory.from_url(
                library=self,
                server_instance=server,
                source_url=document_url,
                page_detail_url=page_detail_url,
                output_dir=output_path,
                page_uuids=page_uuids,
            )
