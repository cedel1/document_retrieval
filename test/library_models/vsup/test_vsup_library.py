"""Tests for VSUPLibrary."""

from unittest.mock import patch

import pytest

from src.library_models.factories.library_factory import LibraryFactory
from src.library_models.vsup.vsup_document import VSUPDocument
from src.library_models.vsup.vsup_library import VSUPLibrary
from test.library_models.vsup.fixtures import (
    DOCUMENT_PID,
    DOCUMENT_URL,
    PAGE_PIDS,
    http_response,
    vsup_api,
    vsup_library,
    vsup_pages,
)


@pytest.mark.parametrize("prefix", VSUPLibrary.server_urls)
def test_from_url_should_select_vsup_library(prefix):
    assert isinstance(LibraryFactory.from_url(f"{prefix}view/{DOCUMENT_PID}"), VSUPLibrary)


@pytest.mark.parametrize("allow_insecure", [False, True])
def test_preprocess_document_from_url_should_build_library_document(vsup_api, vsup_library, tmp_path, allow_insecure):
    document = vsup_library.preprocess_document_from_url(
        DOCUMENT_URL, vsup_library.page_detail_url, str(tmp_path), allow_insecure=allow_insecure
    )

    assert isinstance(document, VSUPDocument)
    assert document.output_dir.parent == tmp_path / "Library_VSUP"
    assert document.title == document.part_title == "Kamenotisk"
    assert document.subtitle == document.part_subtitle == "technika tisku"
    assert document.page_uuids == PAGE_PIDS
    assert all(call.kwargs["verify"] is not allow_insecure for call in vsup_api.call_args_list)


def test_preprocess_document_from_url_should_honor_library_api_endpoint(vsup_api, vsup_library, tmp_path):
    endpoint = "https://another.example.com/api/client/v7.0"
    with patch.object(vsup_library, "base_api_url", endpoint):
        vsup_library.preprocess_document_from_url(DOCUMENT_URL, endpoint, str(tmp_path))

    assert all(call.args[0].startswith(endpoint + "/") for call in vsup_api.call_args_list)
