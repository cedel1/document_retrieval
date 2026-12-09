"""HTTP requests with consistent certificate and retrieval error reporting."""

import logging
from typing import Any

import requests

from src.helper_services.base_getter import is_certificate_verification_error, report_certificate_failure

logger = logging.getLogger(__name__)


# pylint: disable-next=too-few-public-methods
class HttpService:
    """Make REST requests while preserving the application's failure conventions."""

    @staticmethod
    def get(
        url: str,
        document_url: str,
        allow_insecure: bool = False,
        *,
        params: dict[str, Any] | None = None,
        stream: bool = False,
    ) -> requests.Response:
        """Return a successful response for the caller to close, or raise ValueError."""
        response = None
        try:
            response = requests.get(url, params=params, timeout=30, verify=not allow_insecure, stream=stream)
            response.raise_for_status()
            return response
        except requests.RequestException as error:
            if response is not None:
                response.close()
            if isinstance(error, requests.exceptions.SSLError) and is_certificate_verification_error(error):
                raise report_certificate_failure(document_url, url) from error
            logger.exception("HTTP request failed for %s (document: %s): %s", url, document_url, error)
            raise ValueError(f"HTTP request failed for {url}: {error}") from error
