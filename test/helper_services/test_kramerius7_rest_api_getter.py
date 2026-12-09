"""Tests for REST-only Kramerius 7 discovery and MODS metadata."""

from unittest.mock import patch

import pytest

from src.helper_services.kramerius7_rest_api_getter import Kramerius7RestApiGetterMethod
from src.servers.kramerius_7_server import Kramerius7ServerType
from test.library_models.vsup.fixtures import (
    API_URL,
    DOCUMENT_URL,
    MODS,
    PAGE_PIDS,
    http_response,
    vsup_api,
    vsup_pages,
)


@pytest.fixture
def v7_getter():
    return Kramerius7RestApiGetterMethod(
        {
            "base_api_url": API_URL,
            "identifier_pattern": Kramerius7ServerType.document_identifier_url_pattern,
        }
    )


def test_get_pages_should_paginate_in_repository_order(v7_getter, http_response, vsup_pages):
    with (
        patch.object(v7_getter, "PAGE_BATCH_SIZE", 1),
        patch(
            "src.services.http_service.requests.get",
            side_effect=[
                http_response({"response": {"docs": [vsup_pages[0]], "numFound": 2}}),
                http_response({"response": {"docs": [vsup_pages[1]], "numFound": 2}}),
            ],
        ) as get,
    ):
        pages = v7_getter.get_pages(DOCUMENT_URL, {})

    assert pages == PAGE_PIDS
    assert [call.kwargs["params"]["start"] for call in get.call_args_list] == [0, 1]
    assert all(call.kwargs["params"]["rows"] == 1 for call in get.call_args_list)
    assert get.call_args.kwargs["params"]["sort"] == "rels_ext_index.sort asc,pid asc"


def test_get_pages_should_not_drop_pages_with_duplicate_positions(v7_getter, vsup_api, vsup_pages):
    vsup_pages[0]["rels_ext_index.sort"] = 0

    assert set(v7_getter.get_pages(DOCUMENT_URL, {})) == set(PAGE_PIDS)


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"response": {"docs": {}, "numFound": 1}},
        {"response": {"docs": [], "numFound": "0"}},
        {"response": {"docs": [], "numFound": -1}},
        {"response": {"docs": [], "numFound": True}},
        {"response": {"docs": [], "numFound": 1}},
        {"response": {"docs": [{"pid": 123, "rels_ext_index.sort": 0}], "numFound": 1}},
        {"response": {"docs": [{"pid": "page", "rels_ext_index.sort": None}], "numFound": 1}},
    ],
)
def test_get_pages_should_reject_invalid_or_incomplete_responses(v7_getter, http_response, data):
    with patch("src.services.http_service.requests.get", return_value=http_response(data)):
        with pytest.raises(ValueError, match="REST page"):
            v7_getter.get_pages(DOCUMENT_URL, {})


@pytest.mark.parametrize(
    "method, expected",
    [
        ("get_title", "Kamenotisk"),
        ("get_subtitle", "technika tisku"),
        ("get_part_title", "Kamenotisk"),
        ("get_part_subtitle", "technika tisku"),
    ],
)
def test_get_metadata_should_read_primary_mods_fields_without_page_discovery(v7_getter, vsup_api, method, expected):
    assert getattr(v7_getter, method)(DOCUMENT_URL, "") == expected
    assert vsup_api.call_count == 1
    assert vsup_api.call_args.args[0].endswith("/metadata/mods")


def test_get_title_should_prefer_explicit_primary_title(v7_getter, http_response):
    content = b"""<mods xmlns="http://www.loc.gov/mods/v3">
      <titleInfo><title>Other title</title></titleInfo>
      <titleInfo usage="primary"><title>Primary title</title></titleInfo>
    </mods>"""
    with patch("src.services.http_service.requests.get", return_value=http_response(content=content)):
        assert v7_getter.get_title(DOCUMENT_URL, "") == "Primary title"


def test_get_title_should_cache_metadata_for_same_document(v7_getter, vsup_api):
    v7_getter.get_title(DOCUMENT_URL, "")
    v7_getter.get_subtitle(DOCUMENT_URL, "")
    v7_getter.get_part_title(DOCUMENT_URL, "")
    v7_getter.get_part_subtitle(DOCUMENT_URL, "")

    assert vsup_api.call_count == 1


def test_get_title_should_refresh_metadata_for_another_document(v7_getter, vsup_api):
    v7_getter.get_title(DOCUMENT_URL, "")
    v7_getter.get_title("https://kramerius.umprum.cz/view/uuid:1111-2222", "")

    assert vsup_api.call_count == 2


@pytest.mark.parametrize(
    "content",
    [
        b"<invalid",
        b"<unexpected/>",
        b'<mods xmlns="http://www.loc.gov/mods/v3"><titleInfo><title>Title</title></titleInfo></mods>',
    ],
)
def test_get_subtitle_should_use_empty_value_for_unavailable_metadata(v7_getter, http_response, content):
    with patch("src.services.http_service.requests.get", return_value=http_response(content=content)):
        assert v7_getter.get_subtitle(DOCUMENT_URL, "") == ""
