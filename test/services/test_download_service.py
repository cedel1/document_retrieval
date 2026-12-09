"""Tests for the download service orchestration."""

import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from src.services.download_service import DownloadService
from .fixtures import (
    certificate_discovery_error,
    dezoomify_available,
    dezoomify_missing,
    image_url,
    retrieve_image,
    subprocess_run,
)
from test.library_models.vsup.fixtures import http_response


def test_check_dezoomify_rs_should_return_true_when_binary_works(subprocess_run):
    assert DownloadService.check_dezoomify_rs("/opt/dezoomify-rs") is True
    assert subprocess_run.command == ["/opt/dezoomify-rs", "--help"]
    assert subprocess_run.kwargs["timeout"] == 5


def test_check_dezoomify_rs_should_return_false_on_non_zero_exit(subprocess_run):
    subprocess_run.result = SimpleNamespace(returncode=1, stdout="", stderr="bad")

    assert DownloadService.check_dezoomify_rs("dezoomify-rs") is False


def test_check_dezoomify_rs_should_return_false_for_missing_binary(subprocess_run):
    subprocess_run.error = FileNotFoundError("missing")

    assert DownloadService.check_dezoomify_rs("missing-rs") is False


def test_check_dezoomify_rs_should_return_false_on_subprocess_error(subprocess_run):
    subprocess_run.error = subprocess.SubprocessError("bad shell")

    assert DownloadService.check_dezoomify_rs("broken-rs") is False


def test_random_delay_should_use_integer_delay_and_sleep():
    with (
        patch("src.services.download_service.random.randint", return_value=3) as randint,
        patch("src.services.download_service.time.sleep") as sleep,
    ):
        DownloadService.random_delay(1, 10)

    randint.assert_called_once_with(1, 10)
    sleep.assert_called_once_with(3)


def test_random_delay_should_not_sleep_when_disabled():
    with patch("src.services.download_service.time.sleep") as sleep:
        DownloadService.random_delay(0, 0)

    sleep.assert_not_called()


@pytest.mark.parametrize("minimum, maximum", [(1.0, 2), (True, 2), (1, 2.5), (-1, 2), (3, 2)])
def test_random_delay_should_reject_invalid_bounds(minimum, maximum):
    with pytest.raises(ValueError, match="non-negative integers"):
        DownloadService.random_delay(minimum, maximum)


def test_retrieve_dezoomified_image_should_return_false_when_binary_missing(
    dezoomify_missing, subprocess_run, image_url
):
    assert DownloadService.retrieve_dezoomified_image(image_url, output_base="/tmp/out") is False
    assert subprocess_run.calls == []


def test_retrieve_dezoomified_image_should_return_false_on_subprocess_error(
    dezoomify_available, subprocess_run, image_url
):
    subprocess_run.error = subprocess.SubprocessError("shell failure")

    assert DownloadService.retrieve_dezoomified_image(image_url) is False


def test_retrieve_dezoomified_image_should_run_dezoomify_with_args(dezoomify_available, subprocess_run, image_url):
    result = DownloadService.retrieve_dezoomified_image(
        image_url,
        output_base="/tmp/out",
        dezoomify_path="/opt/dezoomify-rs",
        dezoomify_args=["--largest", "--max-width", "4000"],
    )

    assert result is True
    assert len(dezoomify_available.calls) == 1
    assert subprocess_run.command == [
        "/opt/dezoomify-rs",
        "--largest",
        "--max-width",
        "4000",
        image_url,
        "/tmp/out",
    ]
    assert subprocess_run.kwargs["check"] is False
    assert subprocess_run.kwargs["timeout"] == 5 * 60


@pytest.mark.parametrize("minimum, maximum", [(0, 0), (2, 4)])
def test_retrieve_dezoomified_image_should_use_configured_download_delay(
    dezoomify_available, subprocess_run, image_url, minimum, maximum
):
    assert DownloadService.retrieve_dezoomified_image(image_url, download_delay_min=minimum, download_delay_max=maximum)

    assert dezoomify_available.calls == [((minimum, maximum), {})]


def test_retrieve_dezoomified_image_should_return_false_on_timeout(dezoomify_available, subprocess_run, image_url):
    subprocess_run.error = subprocess.TimeoutExpired(cmd=["dezoomify-rs"], timeout=300)

    assert DownloadService.retrieve_dezoomified_image(image_url) is False


def test_retrieve_dezoomified_image_should_return_false_on_nonzero_exit(dezoomify_available, subprocess_run, image_url):
    subprocess_run.result = SimpleNamespace(returncode=2, stdout="", stderr="bad")

    assert DownloadService.retrieve_dezoomified_image(image_url) is False


def test_retrieve_dezoomified_image_should_not_add_accept_invalid_certs_by_default(retrieve_image):
    assert "--accept-invalid-certs" not in retrieve_image(dezoomify_args=["--largest"])


def test_retrieve_dezoomified_image_should_add_accept_invalid_certs_when_insecure(retrieve_image, image_url):
    command = retrieve_image(dezoomify_args=["--largest"], allow_insecure=True)

    assert command == ["dezoomify-rs", "--largest", "--accept-invalid-certs", image_url, "/tmp/out"]


@pytest.mark.parametrize("allow_insecure", [True, False])
def test_retrieve_dezoomified_image_should_keep_single_user_accept_invalid_certs(retrieve_image, allow_insecure):
    command = retrieve_image(dezoomify_args=["--accept-invalid-certs"], allow_insecure=allow_insecure)

    assert command.count("--accept-invalid-certs") == 1


def test_retrieve_dezoomified_image_should_not_modify_given_args_list(retrieve_image):
    args = ["--largest"]

    retrieve_image(dezoomify_args=args, allow_insecure=True)

    assert args == ["--largest"]


def test_retrieve_dezoomified_image_should_warn_concisely_on_certificate_failure(
    dezoomify_available, subprocess_run, image_url, certificate_discovery_error, caplog
):
    subprocess_run.result = SimpleNamespace(returncode=1, stdout="", stderr=certificate_discovery_error)
    document_url = "https://example.com/document?page=1"

    result = DownloadService.retrieve_dezoomified_image(image_url, document_url=document_url)

    assert result is False
    assert document_url in caplog.text
    assert "--allow-insecure" in caplog.text
    assert "contact the server owner" in caplog.text
    assert "certificate verify failed" not in caplog.text
    assert "Traceback" not in caplog.text


def test_retrieve_dezoomified_image_should_log_full_certificate_details_at_debug(
    dezoomify_available, subprocess_run, image_url, certificate_discovery_error, caplog
):
    subprocess_run.result = SimpleNamespace(returncode=1, stdout="", stderr=certificate_discovery_error)

    with caplog.at_level("DEBUG"):
        DownloadService.retrieve_dezoomified_image(image_url)

    assert certificate_discovery_error.strip() in caplog.text


def test_retrieve_dezoomified_image_should_not_hide_mixed_download_errors(
    dezoomify_available, subprocess_run, image_url, certificate_discovery_error, caplog
):
    stderr = certificate_discovery_error + "     - deepzoom: error sending request for url (x): connection timed out\n"
    subprocess_run.result = SimpleNamespace(returncode=1, stdout="", stderr=stderr)

    result = DownloadService.retrieve_dezoomified_image(image_url)

    assert result is False
    assert "connection timed out" in caplog.text
    assert "certificate verify failed" in caplog.text
    assert "--allow-insecure" not in caplog.text


def test_retrieve_dezoomified_image_should_not_hide_unrecognized_discovery_failure(
    dezoomify_available, subprocess_run, image_url, certificate_discovery_error, caplog
):
    stderr = certificate_discovery_error + "     - other: not a valid response\n"
    subprocess_run.result = SimpleNamespace(returncode=1, stdout="", stderr=stderr)

    DownloadService.retrieve_dezoomified_image(image_url)

    assert "not a valid response" in caplog.text
    assert "--allow-insecure" not in caplog.text


def test_retrieve_dezoomified_image_should_not_hide_whitespace_only_discovery_reason(
    dezoomify_available, subprocess_run, image_url, certificate_discovery_error, caplog
):
    stderr = certificate_discovery_error + "     - other: " + " " * 10000 + "\n"
    subprocess_run.result = SimpleNamespace(returncode=1, stdout="", stderr=stderr)

    DownloadService.retrieve_dezoomified_image(image_url)

    assert "certificate verify failed" in caplog.text
    assert "--allow-insecure" not in caplog.text


def test_retrieve_dezoomified_image_should_not_treat_other_tls_failure_as_certificate_failure(
    dezoomify_available, subprocess_run, image_url, certificate_discovery_error, caplog
):
    stderr = certificate_discovery_error.replace("certificate verify failed", "handshake failure")
    subprocess_run.result = SimpleNamespace(returncode=1, stdout="", stderr=stderr)

    DownloadService.retrieve_dezoomified_image(image_url)

    assert "handshake failure" in caplog.text
    assert "--allow-insecure" not in caplog.text


@pytest.mark.parametrize(
    "image_type, extension",
    [
        ("image/jpeg", ".jpg"),
        ("image/png", ".png"),
        ("image/tiff", ".tif"),
        ("image/jp2", ".jp2"),
    ],
)
def test_retrieve_image_should_stream_original_format(http_response, tmp_path, image_type, extension):
    with patch(
        "src.services.http_service.requests.get",
        return_value=http_response(content=b"scan-data", content_type=image_type),
    ) as get:
        result = DownloadService.retrieve_image(
            "https://example.com/image", str(tmp_path / "page"), image_type, document_url="https://example.com/doc"
        )

    assert result is True
    assert (tmp_path / ("page" + extension)).read_bytes() == b"scan-data"
    assert get.call_args.kwargs["stream"] is True
    assert not list(tmp_path.glob("*.part"))


@pytest.mark.parametrize(
    "source, image_type, extension",
    [
        ("scan.jpeg", "image/jpeg", ".jpeg"),
        ("scan.jpe", "image/jpeg", ".jpe"),
        ("scan.jfif", "image/jpeg", ".jfif"),
        ("scan.tiff", "image/tiff", ".tiff"),
        ("scan.jpg2", "image/jp2", ".jpg2"),
        ("scan.JPEG?token=value#preview", "image/jpeg", ".JPEG"),
        ("scan%2Etiff", "image/tiff", ".tiff"),
        ("scan.png", "image/jpeg", ".jpg"),
        ("scan.php?filename=scan.jpeg", "image/jpeg", ".jpg"),
        ("scan?filename=scan.tiff", "image/tiff", ".tif"),
    ],
)
def test_retrieve_image_should_preserve_only_compatible_url_extensions(
    http_response, tmp_path, source, image_type, extension
):
    with patch(
        "src.services.http_service.requests.get",
        return_value=http_response(content=b"scan-data", content_type=image_type),
    ):
        result = DownloadService.retrieve_image(
            f"https://example.com/{source}",
            str(tmp_path / "page"),
            image_type,
            document_url="https://example.com/doc",
        )

    assert result is True
    assert (tmp_path / ("page" + extension)).read_bytes() == b"scan-data"
    assert len(list(tmp_path.iterdir())) == 1


@pytest.mark.parametrize("content, content_type", [(b"", "image/jpeg"), (b"<html>Denied</html>", "text/html")])
def test_retrieve_image_should_not_keep_empty_or_wrong_type_responses(http_response, tmp_path, content, content_type):
    with patch(
        "src.services.http_service.requests.get",
        return_value=http_response(content=content, content_type=content_type),
    ):
        result = DownloadService.retrieve_image(
            "https://example.com/image", str(tmp_path / "page"), "image/jpeg", document_url="https://example.com/doc"
        )

    assert result is False
    assert not list(tmp_path.iterdir())


def test_retrieve_image_should_remove_partial_file_after_stream_failure(http_response, tmp_path):
    import requests

    response = http_response(content=b"", content_type="image/jpeg")

    def chunks(**kwargs):
        yield b"partial scan"
        raise requests.ConnectionError("Interrupted")

    with (
        patch.object(response, "iter_content", side_effect=chunks),
        patch("src.services.http_service.requests.get", return_value=response),
    ):
        result = DownloadService.retrieve_image(
            "https://example.com/image", str(tmp_path / "page"), "image/jpeg", document_url="https://example.com/doc"
        )

    assert result is False
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("extension", [".jpg", ".jpeg", ".tiff"])
def test_retrieve_image_should_not_overwrite_existing_image(tmp_path, extension):
    target = tmp_path / ("page" + extension)
    target.write_bytes(b"existing")

    with patch("src.services.http_service.requests.get") as get:
        result = DownloadService.retrieve_image(
            "https://example.com/image" + extension,
            str(tmp_path / "page"),
            "image/tiff" if extension == ".tiff" else "image/jpeg",
            document_url="https://example.com/doc",
        )

    assert result is False
    assert target.read_bytes() == b"existing"
    assert not list(tmp_path.glob("*.part"))
    get.assert_not_called()


def test_retrieve_image_should_preserve_existing_partial_without_http(tmp_path):
    partial = tmp_path / "page.jpg.part"
    partial.write_bytes(b"another download")

    with patch("src.services.http_service.requests.get") as get:
        result = DownloadService.retrieve_image(
            "https://example.com/image", str(tmp_path / "page"), "image/jpeg", document_url="https://example.com/doc"
        )

    assert result is False
    assert partial.read_bytes() == b"another download"
    assert not (tmp_path / "page.jpg").exists()
    get.assert_not_called()


def test_retrieve_image_should_release_reservation_after_request_failure(tmp_path):
    import requests

    def fail_request(*args, **kwargs):
        assert (tmp_path / "page.jpg.part").exists()
        raise requests.ConnectionError("Connection failed")

    with patch("src.services.http_service.requests.get", side_effect=fail_request):
        result = DownloadService.retrieve_image(
            "https://example.com/image", str(tmp_path / "page"), "image/jpeg", document_url="https://example.com/doc"
        )

    assert result is False
    assert not list(tmp_path.iterdir())


def test_retrieve_image_should_reserve_partial_before_http_and_publish_complete_image(http_response, tmp_path):
    target = tmp_path / "page.jpg"
    partial = tmp_path / "page.jpg.part"
    response = http_response(content=b"", content_type="image/jpeg")

    def get_response(*args, **kwargs):
        assert partial.exists()
        assert (
            DownloadService.retrieve_image(
                "https://example.com/image",
                str(tmp_path / "page"),
                "image/jpeg",
                document_url="https://example.com/doc",
            )
            is False
        )
        assert partial.exists()
        return response

    def chunks(**kwargs):
        assert not target.exists()
        yield b"first chunk"
        assert not target.exists()
        yield b"second chunk"

    with (
        patch("src.services.http_service.requests.get", side_effect=get_response) as get,
        patch.object(response, "iter_content", side_effect=chunks),
    ):
        result = DownloadService.retrieve_image(
            "https://example.com/image", str(tmp_path / "page"), "image/jpeg", document_url="https://example.com/doc"
        )

    assert result is True
    assert target.read_bytes() == b"first chunksecond chunk"
    assert not partial.exists()
    get.assert_called_once()


def test_retrieve_image_should_preserve_image_completed_before_reservation(http_response, tmp_path):
    target = tmp_path / "page.jpg"
    partial = tmp_path / "page.jpg.part"
    original_open = Path.open

    def open_after_another_download(path, mode="r", *args, **kwargs):
        if path == partial and mode == "xb":
            with original_open(target, "wb") as output:
                output.write(b"completed by another download")
        return original_open(path, mode, *args, **kwargs)

    with (
        patch.object(Path, "open", autospec=True, side_effect=open_after_another_download),
        patch(
            "src.services.http_service.requests.get",
            return_value=http_response(content=b"new download", content_type="image/jpeg"),
        ) as get,
    ):
        result = DownloadService.retrieve_image(
            "https://example.com/image", str(tmp_path / "page"), "image/jpeg", document_url="https://example.com/doc"
        )

    assert result is False
    assert target.read_bytes() == b"completed by another download"
    assert not partial.exists()
    get.assert_not_called()


def test_retrieve_image_should_not_remove_next_reservation_after_publication(http_response, tmp_path):
    target = tmp_path / "page.jpg"
    partial = tmp_path / "page.jpg.part"
    original_replace = Path.replace

    def replace_before_next_reservation(path, destination):
        result = original_replace(path, destination)
        with partial.open("xb") as output:
            output.write(b"next reservation")
        return result

    with (
        patch.object(Path, "replace", autospec=True, side_effect=replace_before_next_reservation),
        patch(
            "src.services.http_service.requests.get",
            return_value=http_response(content=b"scan-data", content_type="image/jpeg"),
        ),
    ):
        result = DownloadService.retrieve_image(
            "https://example.com/image", str(tmp_path / "page"), "image/jpeg", document_url="https://example.com/doc"
        )

    assert result is True
    assert target.read_bytes() == b"scan-data"
    assert partial.read_bytes() == b"next reservation"
