"""Tests for DSMODocumentFactory."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from src.library_models.dsmo.dsmo_document_factory import DSMODocumentFactory
from src.library_models.dsmo.dsmo_document_page import DSMODocumentPage
from src.servers.kramerius_5_server import Kramerius5ServerType
from test.library_models.dsmo.fixtures import document_url, dsmo_library_with_kramerius_5_server


def test_from_identifier_should_build_document_with_page_objects(monkeypatch, document_url):
    captured = {}

    def fake_from_uuid(page_uuid, page_url, page_detail_url, index, output_dir):
        captured["args"] = (page_uuid, page_url, page_detail_url, index, output_dir)
        return DSMODocumentPage(page_uuid, page_url, page_detail_url, index, output_dir)

    monkeypatch.setattr(
        "src.library_models.dsmo.dsmo_document_factory.DSMODocumentPageFactory.from_uuid", fake_from_uuid
    )

    document = DSMODocumentFactory.from_identifier(
        "doc-123",
        document_url,
        "",
        "",
        "",
        "",
        "https://example.com/detail",
        output_dir="tmp",
        page_uuids=["page-1"],
    )

    assert document.identifier == "doc-123"
    assert len(document.pages) == 1
    assert document.pages[0].identifier == "page-1"
    assert captured["args"][2] == "https://example.com/detail"


def test_extract_document_uuid_from_url_should_return_uuid_for_library_url(document_url):
    library = SimpleNamespace(server_type=Kramerius5ServerType(base_api_url="https://example.com/api/v5.0/"))

    document_uuid = DSMODocumentFactory._extract_document_uuid_from_url(document_url, library)

    assert document_uuid == "uuid:11111111-1111-1111-1111-111111111111"


def test_extract_document_uuid_from_url_should_raise_when_missing_uuid():
    library = SimpleNamespace(server_type=Kramerius5ServerType(base_api_url="https://example.com/api/v5.0/"))

    with pytest.raises(ValueError, match="Could not extract document UUID"):
        DSMODocumentFactory._extract_document_uuid_from_url("https://example.com/no-uuid-here", library)


def test_from_url_should_discover_pages_when_not_provided(
    dsmo_library_with_kramerius_5_server, monkeypatch, document_url
):

    document = DSMODocumentFactory.from_url(
        dsmo_library_with_kramerius_5_server,
        Kramerius5ServerType(base_api_url="https://example.com/api/v5.0/"),
        document_url,
        page_detail_url="https://example.com/detail",
        output_dir="tmp",
    )

    assert [page.identifier for page in document.pages] == ["page-1", "page-2"]


def test_from_url_should_use_explicit_page_detail_url(dsmo_library_with_kramerius_5_server, monkeypatch, document_url):
    captured = {}

    def fake_from_uuid(page_uuid, page_url, page_detail_url, index, output_dir):
        captured["page_detail_url"] = page_detail_url
        return DSMODocumentPage(page_uuid, page_url, page_detail_url, index, output_dir)

    monkeypatch.setattr(
        "src.library_models.dsmo.dsmo_document_factory.DSMODocumentPageFactory.from_uuid", fake_from_uuid
    )

    DSMODocumentFactory.from_url(
        dsmo_library_with_kramerius_5_server,
        Kramerius5ServerType(base_api_url="https://example.com/api/v5.0/"),
        document_url,
        page_detail_url="https://explicit.example.com/detail",
        output_dir="tmp",
    )

    assert captured["page_detail_url"] == "https://explicit.example.com/detail"


def test_from_url_should_return_empty_title_when_get_document_title_raises_value_error(
    dsmo_library_with_kramerius_5_server, document_url
):
    """Tests that the document title is returned as an empty string when the underlying method raises a ValueError."""
    server_instance = Kramerius5ServerType(base_api_url="https://example.com/api/v5.0/")

    with patch.object(server_instance, "get_document_title", side_effect=ValueError):
        document = DSMODocumentFactory.from_url(
            dsmo_library_with_kramerius_5_server,
            server_instance,
            document_url,
            page_detail_url="https://example.com/detail",
            output_dir="tmp",
        )

        assert document.title == ""


def test_from_url_should_return_empty_subtitle_when_get_document_subtitle_raises_value_error(
    dsmo_library_with_kramerius_5_server, document_url
):
    """Tests that the document subtitle is returned as an empty string when the underlying method raises a ValueError."""
    server_instance = Kramerius5ServerType(base_api_url="https://example.com/api/v5.0/")

    with patch.object(server_instance, "get_document_subtitle", side_effect=ValueError):
        document = DSMODocumentFactory.from_url(
            dsmo_library_with_kramerius_5_server,
            server_instance,
            document_url,
            page_detail_url="https://example.com/detail",
            output_dir="tmp",
        )
        assert document.subtitle == ""


@pytest.mark.parametrize(
    "base_output_dir, document_uuid, document_title, expected_result",
    [
        ("output", "aaaaaa-bbbbbb-cccccc-dddddd", "my_document", "output/aaaaaa-bbbbbb-cccccc-dddddd_my_document"),
        ("output", "aaaaaa-bbbbbb-cccccc-dddddd", "", "output/aaaaaa-bbbbbb-cccccc-dddddd"),
        ("output", "", "my_document", "output/my_document"),
        ("output", "", "", "output"),
        (
            "output directory *",
            "aaaaaa-bbbbbb-cccccc-dddddd",
            "my document",
            "output directory/aaaaaa-bbbbbb-cccccc-dddddd_my document",
        ),
        (
            "output directory :",
            "aaaaaa-bbbbbb-cccccc-dddddd",
            "my /document",
            "output directory/aaaaaa-bbbbbb-cccccc-dddddd_my document",
        ),
        (
            "output directory :\\",
            "aaaaaa-bbbbbb-cccccc-\\dddddd",
            "my /docu\\<me>\\nt",
            "output directory/aaaaaa-bbbbbb-cccccc-dddddd_my document",
        ),
        (
            "output directory",
            "aaaaaa-bbbbbb-cccccc-dddddd",
            "my document name that should be longer than two hundred and fifty five characters but is not"
            " that long so repeat it a couple times - my document name that should be longer than two hundred and "
            "fifty five characters but is not that long so repeat it a couple times",
            "output directory/aaaaaa-bbbbbb-cccccc-dddddd_my document name that should be longer than two hundred"
            " and fifty five characters but is not that long so repeat it a couple times - my document name that "
            "should be longer than two hundred and fifty five characters but is not t",
        ),
    ],
)
# @pytest.mark.filterwarnings("ignore:invalid escape sequence:SyntaxWarning")
def test_create_document_path_should_sanitize_directory_name_properly(
    base_output_dir, document_uuid, document_title, expected_result
):
    """Tests that the document path is sanitized and does not contain invalid characters"""
    result = DSMODocumentFactory._create_document_path(base_output_dir, document_uuid, document_title)

    assert result == expected_result
