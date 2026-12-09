"""Tests for Kramerius 7 server integration."""

from unittest.mock import patch

import pytest
import requests

from src.servers.kramerius_7_server import Kramerius7ServerType
from test.library_models.vsup.fixtures import (
    API_URL,
    DOCUMENT_URL,
    PAGE_PIDS,
    http_response,
    vsup_api,
    vsup_pages,
)


@pytest.fixture
def v7_server():
    return Kramerius7ServerType(base_api_url=API_URL)


def test_get_document_pages_should_discover_pages_using_only_rest(v7_server, vsup_api):
    assert v7_server.get_document_pages(DOCUMENT_URL) == PAGE_PIDS
    assert list(v7_server.document_info_methods) == ["kramerius7_rest_api"]


@pytest.mark.parametrize(
    "method, expected",
    [
        ("get_document_title", "Kamenotisk"),
        ("get_document_subtitle", "technika tisku"),
        ("get_document_part_title", "Kamenotisk"),
        ("get_document_part_subtitle", "technika tisku"),
    ],
)
def test_get_document_metadata_should_load_mods_without_page_discovery(v7_server, vsup_api, method, expected):
    assert getattr(v7_server, method)(DOCUMENT_URL) == expected


@pytest.mark.parametrize(
    "data",
    [
        {"response": {"docs": [], "numFound": 0}},
        {"unexpected": []},
    ],
)
def test_get_document_pages_should_raise_when_pages_are_unavailable(v7_server, http_response, data):
    with patch("src.services.http_service.requests.get", return_value=http_response(data)):
        with pytest.raises(ValueError, match="Could not find pages for Kramerius 7"):
            v7_server.get_document_pages(DOCUMENT_URL)


def test_get_document_title_should_report_http_failure_and_return_empty(v7_server, caplog):
    with patch("src.services.http_service.requests.get", side_effect=requests.ConnectionError("Offline")):
        assert v7_server.get_document_title(DOCUMENT_URL) == ""

    assert "HTTP request failed" in caplog.text
