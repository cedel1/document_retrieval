"""Tests for VSUP page URLs and image routing."""

from unittest.mock import patch

import pytest

from src.library_models.vsup.vsup_document_page import VSUPDocumentPage
from src.services.download_service import DownloadService
from test.library_models.vsup.fixtures import (
    API_URL,
    DOCUMENT_PID,
    DOCUMENT_URL,
    PAGE_PIDS,
    http_response,
    vsup_api,
    vsup_document_page,
    vsup_pages,
)


@pytest.mark.parametrize(
    "suffix, expected",
    [
        ("", "?page=new"),
        ("?page=old", "?page=new"),
        ("?page=old&foo=bar#section", "?foo=bar&page=new#section"),
        ("?page=old&foo=", "?foo=&page=new"),
    ],
)
def test_get_page_url_should_replace_page_query(suffix, expected):
    url = f"https://kramerius.umprum.cz/view/{DOCUMENT_PID}"
    assert VSUPDocumentPage.get_page_url("new", url + suffix) == url + expected


@pytest.mark.parametrize("allow_insecure", [False, True])
def test_download_should_download_full_image_without_dezoomify(vsup_api, vsup_document_page, allow_insecure):
    with patch.object(DownloadService, "retrieve_dezoomified_image") as dezoomify:
        result = vsup_document_page.download(
            dezoomify_path="/missing",
            allow_insecure=allow_insecure,
            download_delay_min=0,
            download_delay_max=0,
        )

    assert result is True
    assert vsup_document_page.output_base.with_name(vsup_document_page.output_base.name + ".jpg").read_bytes() == (
        b"\xff\xd8scan\xff\xd9"
    )
    dezoomify.assert_not_called()
    assert [call.args[0] for call in vsup_api.call_args_list] == [
        f"{API_URL}items/{PAGE_PIDS[0]}/info/image",
        f"{API_URL}items/{PAGE_PIDS[0]}/image",
    ]
    assert all(call.kwargs["verify"] is not allow_insecure for call in vsup_api.call_args_list)


def test_download_should_delegate_tiles_to_dezoomify(http_response, vsup_document_page):
    with (
        patch("src.services.http_service.requests.get", return_value=http_response({"type": "tiles"})),
        patch.object(DownloadService, "random_delay") as delay,
        patch.object(DownloadService, "retrieve_dezoomified_image", return_value=True) as dezoomify,
        patch.object(DownloadService, "retrieve_image") as direct,
    ):
        result = vsup_document_page.download("/tool", ["--largest"], True, download_delay_min=2, download_delay_max=4)

    assert result is True
    delay.assert_called_once_with(2, 4)
    direct.assert_not_called()
    dezoomify.assert_called_once_with(
        properties_download_url=f"{API_URL}items/{PAGE_PIDS[0]}/image/zoomify/ImageProperties.xml",
        output_base=str(vsup_document_page.output_base),
        dezoomify_path="/tool",
        dezoomify_args=["--largest"],
        allow_insecure=True,
        document_url=vsup_document_page.page_url,
        download_delay_min=0,
        download_delay_max=0,
    )


@pytest.mark.parametrize("info", [{"type": "application/pdf"}, {"type": ["tiles"]}, {}, None])
def test_download_should_warn_for_unsupported_image_type(http_response, vsup_document_page, info, caplog):
    with (
        patch("src.services.http_service.requests.get", return_value=http_response(info)),
        patch.object(DownloadService, "retrieve_dezoomified_image") as dezoomify,
        patch.object(DownloadService, "retrieve_image") as direct,
    ):
        result = vsup_document_page.download(download_delay_min=0, download_delay_max=0)

    assert result is False
    assert "Unsupported image type" in caplog.text
    assert vsup_document_page.page_url in caplog.text
    dezoomify.assert_not_called()
    direct.assert_not_called()


def test_download_should_not_fallback_after_direct_download_failure(vsup_api, vsup_document_page):
    with (
        patch.object(DownloadService, "retrieve_image", return_value=False),
        patch.object(DownloadService, "retrieve_dezoomified_image") as dezoomify,
    ):
        assert vsup_document_page.download(download_delay_min=0, download_delay_max=0) is False

    dezoomify.assert_not_called()


@pytest.mark.parametrize("content, status", [(b"Invalid JSON", 200), (b'{"error":"Forbidden"}', 403)])
def test_download_should_report_unavailable_image_info(http_response, vsup_document_page, content, status, caplog):
    with patch(
        "src.services.http_service.requests.get",
        return_value=http_response(content=content, status=status),
    ):
        assert vsup_document_page.download(download_delay_min=0, download_delay_max=0) is False

    assert "/info/image" in caplog.text


def test_download_should_wait_once_before_image_info(vsup_api, vsup_document_page):
    events = []
    original_get = vsup_api.side_effect

    def get(url, **kwargs):
        events.append("request")
        return original_get(url, **kwargs)

    with (
        patch("src.services.download_service.time.sleep", side_effect=lambda seconds: events.append(seconds)),
        patch.object(vsup_api, "side_effect", get),
    ):
        assert vsup_document_page.download(download_delay_min=2, download_delay_max=2)

    assert events == [2, "request", "request"]
