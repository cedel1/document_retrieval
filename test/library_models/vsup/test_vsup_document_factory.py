"""Tests for VSUPDocumentFactory."""

from unittest.mock import patch

import pytest

from src.library_models.vsup.vsup_document import VSUPDocument
from src.library_models.vsup.vsup_document_factory import VSUPDocumentFactory
from src.library_models.vsup.vsup_document_page import VSUPDocumentPage
from src.servers.kramerius_7_server import Kramerius7ServerType
from test.library_models.vsup.fixtures import (
    API_URL,
    DOCUMENT_PID,
    DOCUMENT_URL,
    PAGE_PIDS,
    http_response,
    vsup_api,
    vsup_library,
    vsup_pages,
)


@pytest.fixture
def vsup_server():
    return Kramerius7ServerType(base_api_url=API_URL)


def test_from_identifier_should_build_vsup_pages(tmp_path):
    document = VSUPDocumentFactory.from_identifier(
        DOCUMENT_PID, DOCUMENT_URL, "Title", "", "", "", API_URL, str(tmp_path), PAGE_PIDS
    )

    assert isinstance(document, VSUPDocument)
    assert all(isinstance(page, VSUPDocumentPage) for page in document.pages)
    assert [page.index for page in document.pages] == [1, 2]
    assert document.pages[1].page_url.endswith(f"?page={PAGE_PIDS[1]}")
    assert document.pages[1].page_url.count("?") == 1
    assert document.output_dir.name == DOCUMENT_PID.replace(":", "_") + "_Title"


@pytest.mark.parametrize("page_uuids", [None, PAGE_PIDS[:1], []])
def test_from_url_should_respect_explicit_page_selection(vsup_api, vsup_library, vsup_server, tmp_path, page_uuids):
    document = VSUPDocumentFactory.from_url(vsup_library, vsup_server, DOCUMENT_URL, API_URL, str(tmp_path), page_uuids)

    assert document.page_uuids == (PAGE_PIDS if page_uuids is None else page_uuids)
    assert any(call.args[0].endswith("/search") for call in vsup_api.call_args_list) is (page_uuids is None)
    assert document.title == "Kamenotisk"


@pytest.mark.parametrize("field", ["title", "subtitle", "part_title", "part_subtitle"])
def test_from_url_should_use_empty_metadata_when_server_raises(vsup_api, vsup_library, vsup_server, tmp_path, field):
    with patch.object(vsup_server, f"get_document_{field}", side_effect=ValueError("Metadata unavailable")):
        document = VSUPDocumentFactory.from_url(
            vsup_library, vsup_server, DOCUMENT_URL, API_URL, str(tmp_path), PAGE_PIDS
        )

    assert getattr(document, field) == ""


def test_from_url_should_propagate_unexpected_metadata_errors(vsup_library, vsup_server, tmp_path):
    with patch.object(vsup_server, "get_document_title", side_effect=RuntimeError("Unexpected failure")):
        with pytest.raises(RuntimeError, match="Unexpected failure"):
            VSUPDocumentFactory.from_url(vsup_library, vsup_server, DOCUMENT_URL, API_URL, str(tmp_path), PAGE_PIDS)


def test_from_url_should_raise_when_document_identifier_is_missing(vsup_library, vsup_server):
    with pytest.raises(ValueError, match="Could not extract document UUID"):
        VSUPDocumentFactory.from_url(vsup_library, vsup_server, "https://kramerius.umprum.cz/", API_URL)
