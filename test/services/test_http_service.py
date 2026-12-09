"""Tests for REST error and certificate handling."""

import ssl
from unittest.mock import patch

import pytest
import requests

from src.helper_services.base_getter import CertificateValidationError
from src.services.http_service import HttpService
from test.library_models.vsup.fixtures import DOCUMENT_URL, http_response


@pytest.mark.parametrize(
    "error",
    [
        requests.Timeout("Timed out"),
        requests.ConnectionError("Offline"),
        requests.exceptions.SSLError("TLS handshake failed"),
    ],
)
def test_get_should_report_request_errors(error, caplog):
    with patch("src.services.http_service.requests.get", side_effect=error):
        with pytest.raises(ValueError, match="HTTP request failed"):
            HttpService.get("https://example.com/image", DOCUMENT_URL)

    assert "https://example.com/image" in caplog.text


def test_get_should_raise_certificate_error_with_standard_warning(caplog):
    error = requests.exceptions.SSLError(ssl.SSLCertVerificationError("Certificate invalid"))
    with patch("src.services.http_service.requests.get", side_effect=error):
        with pytest.raises(CertificateValidationError):
            HttpService.get("https://example.com/image", DOCUMENT_URL)

    assert "--allow-insecure" in caplog.text
    assert DOCUMENT_URL in caplog.text
    assert "Traceback" not in caplog.text


def test_get_should_reject_http_errors(http_response):
    with patch("src.services.http_service.requests.get", return_value=http_response(status=403)):
        with pytest.raises(ValueError, match="403"):
            HttpService.get("https://example.com/image", DOCUMENT_URL)
