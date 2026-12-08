"""Tests for DSMOLibrary."""

from unittest.mock import patch

import pytest

from src.library_models.dsmo.dsmo_library import DSMOLibrary


def test_init_should_use_expected_server_metadata():
    library = DSMOLibrary("https://www.digitalniknihovna.cz/dsmo/view/uuid:11111111-1111-1111-1111-111111111111")

    assert library.library_name == "Library_DSMO"
    assert library.server_urls[0].startswith("https://www.digitalniknihovna.cz/dsmo/")
    assert library.page_detail_url == "https://digitalnistudovna.army.cz/"


def test_init_should_handle_missing_document_url():
    library = DSMOLibrary()

    assert library.library_url == ""
    assert library.documents == []


@pytest.mark.parametrize("base_api_url", [None, "https://example.com/custom/api/"])
@pytest.mark.parametrize("allow_insecure", [False, True])
def test_preprocess_document_from_url_should_pass_through_arguments(base_api_url, allow_insecure):
    captured = {}

    def fake_from_url(library, server_instance, source_url, page_detail_url, output_dir, page_uuids=None):
        captured["library"] = library
        captured["server_instance"] = server_instance
        captured["source_url"] = source_url
        captured["page_detail_url"] = page_detail_url
        captured["output_dir"] = output_dir
        captured["page_uuids"] = page_uuids
        server_instance.set_next_getter()
        captured["getter"] = server_instance.active_getter_instance
        return {"source_url": source_url}

    library = DSMOLibrary("https://www.digitalniknihovna.cz/dsmo/view/uuid:11111111-1111-1111-1111-111111111111")
    with (
        patch("src.library_models.dsmo.dsmo_library.DSMODocumentFactory.from_url", side_effect=fake_from_url),
        patch.object(library, "base_api_url", library.base_api_url if base_api_url is None else base_api_url),
    ):
        result = library.preprocess_document_from_url(
            "https://www.digitalniknihovna.cz/dsmo/view/uuid:11111111-1111-1111-1111-111111111111",
            page_detail_url="https://digitalnistudovna.army.cz/",
            output_dir="tmp",
            page_uuids=["page-1"],
            allow_insecure=allow_insecure,
        )

    assert result == {
        "source_url": "https://www.digitalniknihovna.cz/dsmo/view/uuid:11111111-1111-1111-1111-111111111111"
    }
    assert captured["output_dir"] == "tmp/Library_DSMO"
    assert captured["page_uuids"] == ["page-1"]
    assert captured["getter"].base_api_url == (
        base_api_url if base_api_url is not None else "https://digitalnistudovna.mo.gov.cz/search/api/v5.0/"
    )
    assert captured["getter"].allow_insecure is allow_insecure
