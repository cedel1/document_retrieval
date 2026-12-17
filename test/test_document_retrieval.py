"""Tests for document_retrieval.py methods."""

import logging
import os
import signal
import sys
from multiprocessing.pool import AsyncResult
from pathlib import Path
from threading import Barrier
from unittest.mock import ANY, MagicMock, Mock, call, patch

import pytest

# Add the parent directory to the path to import the module
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# Import the functions to test
from document_retrieval import (
    build_additional_args,
    build_parser,
    build_settings,
    create_output_directory,
    get_document_urls,
    get_library_document,
    log_result_errors,
    main,
    preprocess_documents,
    process_documents,
    process_library_documents,
)
from src.helpers.download_control import DownloadSession
from src.helpers.exceptions import CertificateValidationError, ConfigError, DownloadCancelled
from src.library_models.base.base_library import PageDownloadResult
from src.settings.settings import Settings
from .fixtures import (
    mock_library,
    mock_document,
    temp_documents_file,
    main_env,
    run_cli,
    library_download_env,
    concurrent_library_download_env,
    out_of_order_library_download_env,
    signal_cli,
)


class CertificateFailingLibrary:
    """Importable worker fixture for multiprocessing certificate failures."""

    library_name = "CertificateFailingLibrary"
    page_detail_url = "https://example.com/"

    def preprocess_document_from_url(self, document_url, **kwargs):
        raise CertificateValidationError(f"Certificate validation failed for {document_url}")


def test_get_document_urls_should_ignore_comments_and_whitespace(temp_documents_file):
    """Test that get_document_urls ignores comments and strips whitespace."""
    urls = list(get_document_urls(temp_documents_file))

    assert len(urls) == 4
    assert urls == [
        "https://example.com/doc1",
        "https://example.com/doc2",
        "https://example.com/doc3",
        "https://example.com/doc4",
    ]


def test_get_document_urls_should_return_empty_list_for_empty_file(tmp_path):
    """Test that get_document_urls handles empty files."""
    empty_file = tmp_path / "empty.txt"
    empty_file.write_text("")

    urls = list(get_document_urls(empty_file))
    assert urls == []


def test_get_document_urls_should_return_empty_list_for_only_comments(tmp_path):
    """Test that get_document_urls handles files with only comments."""
    comments_file = tmp_path / "comments.txt"
    comments_file.write_text("# comment 1\n# comment 2\n")

    urls = list(get_document_urls(comments_file))
    assert urls == []


def test_get_document_urls_should_skip_empty_lines(tmp_path):
    """Test that get_document_urls ignores empty lines."""
    comments_file = tmp_path / "comments.txt"
    comments_file.write_text("url 1\n\n# comment 2\n")

    urls = list(get_document_urls(comments_file))
    assert urls == ["url 1"]


def test_get_library_document_should_return_document_on_success(mock_library, mock_document):
    """Test that get_library_document successfully preprocesses a document."""
    # Create a mock library class that returns our mock instance when instantiated
    mock_library_class = Mock()
    mock_library_instance = mock_library
    mock_library_instance.preprocess_document_from_url.return_value = mock_document
    mock_library_instance.__str__ = Mock(return_value="MockLibrary")
    mock_library_class.return_value = mock_library_instance

    document, library_name = get_library_document("https://example.com/doc", "output", None, mock_library_class)

    assert document == mock_document
    assert library_name == "MockLibrary"
    mock_library_instance.preprocess_document_from_url.assert_called_once_with(
        "https://example.com/doc",
        page_detail_url=mock_library_instance.page_detail_url,
        output_dir="output",
        page_uuids=None,
        allow_insecure=False,
    )


def test_get_library_document_should_raise_value_error_on_failure():
    """Test that get_library_document raises ValueError on preprocessing failure."""
    # Create a mock library class that raises ValueError when preprocess_document_from_url is called
    mock_library_class = Mock()
    mock_library_instance = Mock()
    mock_library_instance.preprocess_document_from_url.side_effect = ValueError("Network error")
    mock_library_instance.page_detail_url = "https://example.com/page"
    mock_library_class.return_value = mock_library_instance

    with pytest.raises(ValueError, match="Network error"):
        get_library_document("https://example.com/doc", "output", None, mock_library_class)


def test_preprocess_documents_should_use_multiprocessing_pool(temp_documents_file, mock_library, mock_document):
    """Test that preprocess_documents uses multiprocessing to process documents."""
    mock_library.preprocess_document_from_url.return_value = mock_document
    mock_library.__str__ = Mock(return_value="MockLibrary")

    with patch("document_retrieval.LibraryFactory") as mock_factory:
        mock_factory.from_url.return_value = mock_library

        with patch("document_retrieval.Pool") as mock_pool:
            # Setup mock pool behavior
            mock_pool_instance = MagicMock()
            mock_pool.return_value.__enter__.return_value = mock_pool_instance

            # Mock the async results - we need 4 results for 4 URLs
            mock_results = []
            for _ in range(4):  # 4 URLs in the test file
                mock_result = MagicMock(spec=AsyncResult)
                mock_result.get.return_value = (mock_document, "MockLibrary")
                mock_results.append(mock_result)

            mock_pool_instance.apply_async.side_effect = mock_results

            libraries, _, _ = preprocess_documents(temp_documents_file, "output", None)

            assert "MockLibrary" in libraries
            assert libraries["MockLibrary"] == mock_library
            # Should be called 4 times for 4 documents
            assert mock_library.append_preprocessed_document.call_count == 4


@pytest.mark.parametrize(
    "exception_type, exception_message",
    [
        (TimeoutError, "Result retrieval timed out"),
        (ValueError, "Invalid result format"),
    ],
)
def test_preprocess_documents_should_handle_exceptions_gracefully(
    temp_documents_file, mock_library, exception_type, exception_message
):
    """Test that preprocess_documents handles caught exceptions from result.get() gracefully."""
    mock_library.__str__ = Mock(return_value="MockLibrary")

    with patch("document_retrieval.LibraryFactory") as mock_factory:
        mock_factory.from_url.return_value = mock_library

        with patch("document_retrieval.Pool") as mock_pool:
            with patch("document_retrieval.logger") as mock_logger:
                # Setup mock pool behavior
                mock_pool_instance = MagicMock()
                mock_pool.return_value.__enter__.return_value = mock_pool_instance

                # Mock results that raise the specified exception when get() is called
                # We need 4 results for 4 URLs in the test file
                mock_results = []
                for _ in range(4):
                    mock_result = MagicMock(spec=AsyncResult)
                    mock_result.get.side_effect = exception_type(exception_message)
                    mock_results.append(mock_result)

                mock_pool_instance.apply_async.side_effect = mock_results

                # Should not raise an exception, but handle it gracefully
                libraries, _, _ = preprocess_documents(temp_documents_file, "output", None)

                # Library should still be created but document should not be appended
                assert "MockLibrary" in libraries
                assert libraries["MockLibrary"] == mock_library
                # Should not be called due to the exceptions
                assert mock_library.append_preprocessed_document.call_count == 0
                # Should log the exception for each of the 4 failed results
                assert mock_logger.exception.call_count == 4
                # Verify the log message format
                for call in mock_logger.exception.call_args_list:
                    assert "Failed to retrieve result:" in str(call[0][0])


def test_preprocess_documents_should_propagate_unexpected_exceptions(temp_documents_file, mock_library):
    """Test that preprocess_documents propagates exceptions that are not TimeoutError or ValueError."""
    mock_library.__str__ = Mock(return_value="MockLibrary")

    with patch("document_retrieval.LibraryFactory") as mock_factory:
        mock_factory.from_url.return_value = mock_library

        with patch("document_retrieval.Pool") as mock_pool:
            # Setup mock pool behavior
            mock_pool_instance = MagicMock()
            mock_pool.return_value.__enter__.return_value = mock_pool_instance

            # Mock a result that raises a different exception when get() is called
            mock_result = MagicMock(spec=AsyncResult)
            mock_result.get.side_effect = RuntimeError("Unexpected error")
            mock_pool_instance.apply_async.return_value = mock_result

            # Should raise the exception since it's not caught
            with pytest.raises(RuntimeError, match="Unexpected error"):
                preprocess_documents(temp_documents_file, "output", None)


def test_preprocess_documents_should_handle_library_failure_gracefully(temp_documents_file):
    """Test that preprocess_documents handles library creation failures gracefully."""
    with patch("document_retrieval.LibraryFactory") as mock_factory:
        mock_factory.from_url.side_effect = ValueError("Invalid URL")

        with patch("document_retrieval.Pool") as mock_pool:
            mock_pool_instance = MagicMock()
            mock_pool.return_value.__enter__.return_value = mock_pool_instance

            libraries, _, _ = preprocess_documents(temp_documents_file, "output", None)

            assert libraries == {}


def test_process_library_documents_should_return_no_failures_on_success(mock_library, mock_document):
    mock_library.documents = [mock_document]
    mock_library.process_document.return_value = PageDownloadResult(1, 0)

    result = process_library_documents(mock_library, {}, "output")

    assert result == []


def test_process_library_documents_should_report_document_exception(mock_library, mock_document):
    mock_library.documents = [mock_document]
    mock_library.process_document.side_effect = Exception("Processing error")

    result = process_library_documents(mock_library, {}, "output")

    assert result == [(mock_document.source_url, None)]


def test_process_library_documents_should_continue_after_document_exception(mock_library):
    doc1 = Mock(source_url="https://example.com/doc1")
    doc2 = Mock(source_url="https://example.com/doc2")
    mock_library.documents = [doc1, doc2]
    mock_library.process_document.side_effect = [Exception("doc1 failed"), PageDownloadResult(1, 0)]

    result = process_library_documents(mock_library, {}, "output")

    assert result == [(doc1.source_url, None)]
    assert mock_library.process_document.call_count == 2


def test_process_library_documents_should_return_no_failures_for_empty_library(mock_library):
    mock_library.documents = []

    assert process_library_documents(mock_library, {}, "output") == []


def test_process_library_documents_should_pass_additional_args(mock_library, mock_document):
    mock_library.documents = [mock_document]
    mock_library.process_document.return_value = PageDownloadResult(1, 0)
    additional_args = {"--pages": ["page1", "page2"], "dezoomify-path": "/custom/path"}

    process_library_documents(mock_library, additional_args, "output")

    mock_library.process_document.assert_called_once_with(mock_document, additional_args, "output")


@pytest.mark.parametrize(
    "option",
    [
        "config",
        "documents_file",
        "verbose",
        "processes",
        "pages",
        "output",
        "dezoomify_path",
        "dezoomify_args",
        "images_subfolder",
    ],
)
def test_build_parser_should_default_config_aware_options_to_none(option):
    """Test that options also settable in the config file default to None (not given)."""
    args = build_parser().parse_args([])

    assert getattr(args, option) is None


def test_build_parser_should_parse_config_option():
    """Test that --config is parsed."""
    assert build_parser().parse_args(["--config", "x.toml"]).config == "x.toml"


def test_build_additional_args_should_include_dezoomify_path_and_args():
    """Test that dezoomify path and args are always present."""
    settings = Settings(dezoomify_path="/dz", dezoomify_args=["--a"])

    assert build_additional_args(settings, "Lib") == {
        "dezoomify-path": "/dz",
        "dezoomify-args": ["--a"],
        "allow-insecure": False,
        "images-subfolder": None,
        "download-delay-min": 1,
        "download-delay-max": 10,
    }


def test_build_additional_args_should_include_pages_when_set():
    """Test that pages are passed through when set."""
    assert build_additional_args(Settings(pages=["p1"]), "Lib")["--pages"] == ["p1"]


@pytest.mark.parametrize("minimum, maximum", [(0, 0), (2, 5)])
def test_build_parser_should_parse_integer_download_delays(minimum, maximum):
    args = build_parser().parse_args(
        [
            "--download-delay-min",
            str(minimum),
            "--download-delay-max",
            str(maximum),
        ]
    )

    assert (args.download_delay_min, args.download_delay_max) == (minimum, maximum)


@pytest.mark.parametrize("option", ["--download-delay-min", "--download-delay-max"])
@pytest.mark.parametrize("value", ["1.0", "-1", "false"])
def test_build_parser_should_reject_invalid_download_delays(option, value):
    with pytest.raises(SystemExit):
        build_parser().parse_args([option, value])


@pytest.mark.parametrize("library_name, expected", [("Library_VSUP", (2, 5)), ("Library_DSMO", (1, 10))])
def test_build_additional_args_should_include_library_download_delays(library_name, expected):
    settings = Settings(library_download_delay_min={"Library_VSUP": 2}, library_download_delay_max={"Library_VSUP": 5})

    args = build_additional_args(settings, library_name)

    assert (args["download-delay-min"], args["download-delay-max"]) == expected


def test_build_additional_args_should_use_library_specific_dezoomify_args():
    """Test that library-specific dezoomify args are used for the matching library."""
    settings = Settings(dezoomify_args=["--g"], library_dezoomify_args={"Lib": ["--l"]})

    assert build_additional_args(settings, "Lib")["dezoomify-args"] == ["--l"]


def test_main_should_use_values_from_explicit_config_file(main_env):
    """Test that main takes documents_file, output and processes from the config file."""
    config = main_env.write_config(f'documents_file = "docs.txt"\noutput = "out"\nprocesses = 2\n')

    main(["--config", str(config)])

    main_env.preprocess.assert_called_once_with(
        main_env.tmp_path / "docs.txt",
        output_dir=str(main_env.tmp_path / "out"),
        page_uuids=None,
        processes=2,
        settings=ANY,
    )


def test_main_should_prefer_cli_options_over_config_file(main_env):
    """Test that CLI options override the config file."""
    config = main_env.write_config('documents_file = "docs.txt"\nprocesses = 2\n')
    cli_output = str(main_env.tmp_path / "cli_out")

    main(["--config", str(config), "--documents_file", "cli.txt", "--output", cli_output, "--processes", "4"])

    main_env.preprocess.assert_called_once_with(
        Path("cli.txt"), output_dir=cli_output, page_uuids=None, processes=4, settings=ANY
    )


def test_main_should_auto_load_config_from_script_directory(main_env):
    """Test that document_retrieval.toml next to the script is used when --config is absent."""
    main_env.write_config('documents_file = "docs.txt"\noutput = "out"\n')

    main([])

    assert main_env.preprocess.call_args.args[0] == main_env.tmp_path / "docs.txt"


def test_main_should_use_cli_only_when_default_config_is_missing(main_env):
    """Test that a missing auto-discovered config is ignored."""
    main(["--documents_file", "cli.txt", "--output", str(main_env.tmp_path / "out")])

    assert main_env.preprocess.call_args.args[0] == Path("cli.txt")


def test_main_should_raise_when_explicit_config_is_missing(main_env):
    """Test that a missing --config file stops execution with a ConfigError."""
    missing_path = str(main_env.tmp_path / "missing.toml")

    with pytest.raises(ConfigError, match="Config file not found"):
        main(["--config", missing_path])

    main_env.preprocess.assert_not_called()


def test_main_should_raise_when_config_is_invalid(main_env):
    """Test that an invalid config stops execution with a ConfigError."""
    config = main_env.write_config("unknown_key = 1")

    config_arg = str(config)

    with pytest.raises(ConfigError, match="Unknown config key"):
        main(["--config", config_arg])

    main_env.preprocess.assert_not_called()


def test_main_should_exit_when_documents_file_is_not_set(main_env):
    """Test that main exits with an error when no documents file is given anywhere."""
    with pytest.raises(SystemExit):
        main([])

    main_env.preprocess.assert_not_called()


def test_main_should_pass_library_specific_dezoomify_args_to_processing(main_env):
    """Test that [library.<library_name>] dezoomify_args reach the library processing."""
    config = main_env.write_config(
        'documents_file = "docs.txt"\noutput = "out"\ndezoomify_args = ["--g"]\n'
        '[library.Library_DSMO]\ndezoomify_args = ["--l"]\n'
    )

    main(["--config", str(config)])

    additional_args = main_env.process.call_args.args[1]
    assert additional_args == {
        "dezoomify-path": "dezoomify-rs",
        "dezoomify-args": ["--l"],
        "allow-insecure": False,
        "images-subfolder": None,
        "download-delay-min": 1,
        "download-delay-max": 10,
    }


@pytest.mark.parametrize("argv, expected", [(["--verbose"], True), (["--no-verbose"], False)])
def test_build_parser_should_parse_verbose_flags(argv, expected):
    """Test that --verbose and --no-verbose set an explicit boolean value."""
    assert build_parser().parse_args(argv).verbose is expected


def test_main_should_let_no_verbose_override_verbose_config(main_env):
    """Test that --no-verbose on the command line wins over verbose = true in the config file."""
    config = main_env.write_config('documents_file = "docs.txt"\noutput = "out"\nverbose = true\n')
    config_arg = str(config)

    with patch("document_retrieval.logging.basicConfig") as basic_config:
        main(["--config", config_arg, "--no-verbose"])

    assert basic_config.call_args.kwargs["level"] == logging.INFO


@pytest.mark.parametrize("library_name, expected", [("Lib", True), ("Other", False)])
def test_build_additional_args_should_include_allow_insecure_for_library(library_name, expected):
    settings = Settings(allow_insecure=False, library_allow_insecure={"Lib": True})

    assert build_additional_args(settings, library_name)["allow-insecure"] is expected


@pytest.mark.parametrize("argv, expected", [([], None), (["--allow-insecure"], True), (["--no-allow-insecure"], False)])
def test_build_parser_should_parse_allow_insecure(argv, expected):
    assert build_parser().parse_args(argv).allow_insecure is expected


def test_get_library_document_should_pass_allow_insecure_to_library(mock_library, mock_document):
    mock_library_class = Mock(return_value=mock_library)
    mock_library.preprocess_document_from_url.return_value = mock_document

    get_library_document("https://example.com/doc", "output", None, mock_library_class, True)

    assert mock_library.preprocess_document_from_url.call_args.kwargs["allow_insecure"] is True


def test_preprocess_documents_should_pass_library_allow_insecure_to_worker(temp_documents_file, mock_library):
    mock_library.library_name = "Library_DSMO"
    settings = Settings(library_allow_insecure={"Library_DSMO": True})

    with patch("document_retrieval.LibraryFactory") as mock_factory, patch("document_retrieval.Pool") as mock_pool:
        mock_factory.from_url.return_value = mock_library
        pool = MagicMock()
        mock_pool.return_value.__enter__.return_value = pool
        pool.apply_async.return_value.get.return_value = (Mock(title="t", identifier="i"), str(mock_library))

        preprocess_documents(temp_documents_file, "output", None, settings=settings)

    assert all(call.kwargs["args"][4] is True for call in pool.apply_async.call_args_list)


def test_main_should_pass_allow_insecure_from_config_per_library(main_env):
    config = main_env.write_config('documents_file = "docs.txt"\n[library.Library_DSMO]\nallow_insecure = true\n')

    main(["--config", str(config)])

    assert main_env.process.call_args.args[1]["allow-insecure"] is True


def test_main_should_let_cli_no_allow_insecure_override_config(main_env):
    config = main_env.write_config(
        'documents_file = "docs.txt"\nallow_insecure = true\n[library.Library_DSMO]\nallow_insecure = true\n'
    )

    main(["--config", str(config), "--no-allow-insecure"])

    assert main_env.process.call_args.args[1]["allow-insecure"] is False


def test_main_should_validate_certificates_by_default(main_env):
    config = main_env.write_config('documents_file = "docs.txt"\n')

    main(["--config", str(config)])

    assert main_env.process.call_args.args[1]["allow-insecure"] is False


@pytest.mark.parametrize("contents", ["", "\n# comment\n  \n"])
def test_preprocess_documents_should_warn_when_file_has_no_urls(tmp_path, contents, caplog):
    documents_file = tmp_path / "documents.txt"
    documents_file.write_text(contents, encoding="utf-8")

    with patch("document_retrieval.Pool") as pool:
        result = preprocess_documents(documents_file)

    assert result == ({}, [], 0)
    assert "No document URLs" in caplog.text
    pool.assert_not_called()


def test_preprocess_documents_should_return_failed_library_urls(temp_documents_file):
    with (
        patch("document_retrieval.LibraryFactory.from_url", side_effect=ValueError("bad URL")),
        patch("document_retrieval.Pool"),
    ):
        libraries, failed_urls, count = preprocess_documents(temp_documents_file)

    assert libraries == {}
    assert failed_urls == list(get_document_urls(temp_documents_file))
    assert count == 4


def test_preprocess_documents_should_preserve_certificate_failure_across_worker(tmp_path, caplog):
    documents_file = tmp_path / "documents.txt"
    documents_file.write_text("https://example.com/doc\n", encoding="utf-8")

    with patch("document_retrieval.LibraryFactory.from_url", return_value=CertificateFailingLibrary()):
        _, failed_urls, count = preprocess_documents(documents_file, processes=1)

    assert failed_urls == ["https://example.com/doc"]
    assert count == 1
    assert "RemoteTraceback" not in caplog.text
    assert "Traceback" not in caplog.text


def test_process_library_documents_should_report_failed_page_counts(mock_library, mock_document):
    mock_library.documents = [mock_document]
    mock_library.process_document.return_value = PageDownloadResult(8, 1, 1)

    result = process_library_documents(mock_library, {}, "output")

    assert result == [(mock_document.source_url, PageDownloadResult(8, 1, 1))]


def test_main_should_return_zero_when_all_documents_succeed(main_env):
    config = main_env.write_config('documents_file = "docs.txt"\n')

    assert main(["--config", str(config)]) == 0


def test_main_should_return_zero_without_success_summary_for_empty_input(main_env, caplog):
    config = main_env.write_config('documents_file = "docs.txt"\n')
    main_env.preprocess.return_value = ({}, [], 0)

    with caplog.at_level(logging.INFO):
        result = main(["--config", str(config)])

    assert result == 0
    assert "All documents processed successfully" not in caplog.text


def test_main_should_report_preprocessing_failure_even_when_other_documents_succeed(main_env, caplog):
    config = main_env.write_config('documents_file = "docs.txt"\n')
    libraries, _, _ = main_env.preprocess.return_value
    main_env.preprocess.return_value = (libraries, ["https://example.com/failed"], 2)

    result = main(["--config", str(config)])

    assert result == 1
    assert "https://example.com/failed" in caplog.text
    assert "All documents processed successfully" not in caplog.text


def test_main_should_report_page_failure_counts(main_env, caplog):
    config = main_env.write_config('documents_file = "docs.txt"\n')
    main_env.process.return_value = [("https://example.com/doc", PageDownloadResult(8, 1, 1))]

    result = main(["--config", str(config)])

    assert result == 1
    assert "https://example.com/doc: 8 succeeded, 1 failed, 1 not attempted" in caplog.text


@pytest.mark.parametrize("library_count", [1, 3])
def test_main_should_download_libraries_concurrently_with_sequential_documents_and_pages(
    concurrent_library_download_env,
):
    env = concurrent_library_download_env

    assert main(env.argv) == 0

    for library_index, library in enumerate(env.libraries):
        assert env.completed_pages[library_index] == [(0, 0), (0, 1), (1, 0), (1, 1)]
        for document in library.documents:
            for page in document.pages:
                page.download.assert_called_once()


def test_main_should_apply_library_specific_page_delays(library_download_env):
    env = library_download_env(3)

    assert main(env.argv) == 0

    assert sorted(call.args for call in env.delay.call_args_list) == sorted([(2, 3), (4, 5), (1, 10)] * 4)


@pytest.mark.parametrize("library_index, expected", [(0, ["--dsmo"]), (1, ["--vsup"]), (2, [])])
def test_main_should_pass_library_specific_dezoomify_args(library_download_env, library_index, expected):
    env = library_download_env(3)

    main(env.argv)

    for document in env.libraries[library_index].documents:
        for page in document.pages:
            assert page.download.call_args.kwargs["dezoomify_args"] == expected


def test_process_library_documents_should_propagate_cancellation(mock_library, mock_document, caplog):
    mock_library.documents = [mock_document, Mock(source_url="https://example.com/later")]
    mock_library.process_document.side_effect = DownloadCancelled

    with pytest.raises(DownloadCancelled):
        process_library_documents(mock_library, {}, "output")

    mock_library.process_document.assert_called_once()
    assert "Failed to process document" not in caplog.text


def test_main_should_stop_remaining_documents_after_active_pages_finish(library_download_env):
    env = library_download_env(2)
    session = DownloadSession()
    active_pages = Barrier(2)

    def finish_active_page(**kwargs):
        active_pages.wait(timeout=5)
        session.cancel()
        return True

    for library in env.libraries:
        library.documents[0].pages[-1].download.side_effect = finish_active_page

    with patch("src.helpers.download_control.DownloadSession", return_value=session):
        assert main(env.argv) == 130

    for library in env.libraries:
        library.documents[1].create_properties_file.assert_not_called()
        for page in library.documents[1].pages:
            page.download.assert_not_called()


@pytest.mark.parametrize("selected_pages", [None, ["p1", "p2"]], ids=["discovered", "explicit"])
@pytest.mark.parametrize("signal_number, expected_status", [(signal.SIGINT, 130), (signal.SIGTERM, 143)])
def test_main_should_cancel_pending_page_delays(signal_cli, selected_pages, signal_number, expected_status):
    cli = signal_cli("delay", selected_pages)

    cli.interrupt(signal_number)
    result = cli.finish()

    assert result.returncode == expected_status, result.stderr
    assert not list((cli.root / "out").glob("*.jpg"))


@pytest.mark.parametrize("stage", ["stream", "tool"])
def test_main_should_finish_active_page_before_stopping(signal_cli, stage):
    cli = signal_cli(stage)

    cli.interrupt()
    cli.wait_for_stop()
    assert cli.process.poll() is None
    result = cli.finish()

    assert result.returncode == 130, result.stderr
    images = list((cli.root / "out").glob("*.jpg"))
    assert len(images) == 1
    assert images[0].read_bytes() == (b"first chunksecond chunk" if stage == "stream" else b"tool scan")
    assert not list((cli.root / "out").glob("*.part"))


def test_main_should_keep_repeated_interrupts_graceful(signal_cli):
    cli = signal_cli("tool")

    cli.interrupt()
    cli.wait_for_stop()
    cli.interrupt()
    cli.interrupt()
    result = cli.finish()

    assert result.returncode == 130, result.stderr
    assert result.stderr.count("Stopping downloads;") == 1
    assert len(list((cli.root / "out").glob("*.jpg"))) == 1


def test_main_should_not_report_interruption_as_download_failure(main_env, caplog):
    config = main_env.write_config('documents_file = "docs.txt"\n')
    main_env.process.side_effect = DownloadCancelled

    assert main(["--config", str(config)]) == 130

    assert "Failed to process document" not in caplog.text
    assert "All documents processed successfully" not in caplog.text


@pytest.mark.parametrize(
    "failure_kind, expected_summary",
    [
        ("document-exception", None),
        ("page-exception", "0 succeeded, 1 failed, 1 not attempted"),
        ("page-failure", "1 succeeded, 1 failed, 0 not attempted"),
    ],
)
def test_main_should_continue_other_documents_and_libraries_when_download_fails(
    library_download_env, failure_kind, expected_summary, caplog
):
    env = library_download_env(2)
    failed_document = env.libraries[0].documents[0]
    if failure_kind == "document-exception":
        failed_document.create_properties_file.side_effect = OSError("Cannot create properties")
    elif failure_kind == "page-exception":
        failed_document.pages[0].download.side_effect = RuntimeError("Cannot download page")
    else:
        failed_document.pages[0].download.return_value = False

    assert main(env.argv) == 1

    summary = caplog.text.split("Some documents failed to process:")[1]
    assert failed_document.source_url in summary
    if expected_summary is not None:
        assert expected_summary in summary
    for library in env.libraries:
        assert library.process_document.call_count == 2
        for page in library.documents[1].pages:
            page.download.assert_called_once()
    assert "All documents processed successfully" not in caplog.text


def test_main_should_report_failures_in_library_order_when_libraries_finish_out_of_order(
    out_of_order_library_download_env, caplog
):
    env = out_of_order_library_download_env

    assert main(env.argv) == 1

    summary = caplog.text.split("Some documents failed to process:")[1]
    assert summary.index(env.libraries[0].documents[0].source_url) < summary.index(
        env.libraries[1].documents[0].source_url
    )


@pytest.mark.parametrize(
    "library_count, has_failure",
    [(0, False), (0, True), (2, True)],
)
def test_main_should_skip_download_workers_when_no_library_has_documents(
    library_download_env, library_count, has_failure, caplog
):
    failed_urls = ["https://example.com/failed"] if has_failure else []
    env = library_download_env(library_count, document_count=0, failed_urls=failed_urls)

    with patch("document_retrieval.ThreadPoolExecutor") as executor:
        assert main(env.argv) == int(has_failure)

    executor.assert_not_called()
    if has_failure:
        assert failed_urls[0] in caplog.text


def test_cli_should_exit_zero_for_empty_input(run_cli):
    result = run_cli("# no URLs\n")

    assert result.returncode == 0
    assert "No document URLs" in result.stderr


def test_cli_should_exit_one_when_document_preprocessing_fails(run_cli):
    result = run_cli("https://example.com/not-supported\n")

    assert result.returncode == 1
    assert "https://example.com/not-supported" in result.stderr
    assert "All documents processed successfully" not in result.stderr


@pytest.mark.parametrize("library_name, expected", [("Lib", "lib_images"), ("Other", "images")])
def test_build_additional_args_should_include_images_subfolder_for_library(library_name, expected):
    settings = Settings(images_subfolder="images", library_images_subfolder={"Lib": "lib_images"})

    assert build_additional_args(settings, library_name)["images-subfolder"] == expected


def test_build_parser_should_parse_images_subfolder():
    assert build_parser().parse_args(["--images-subfolder", "images"]).images_subfolder == "images"


@pytest.mark.parametrize("value", ["", "..", ".", "a/b", "a\\b", "/abs"])
def test_build_parser_should_reject_invalid_images_subfolder(value, capsys):
    parser = build_parser()

    with pytest.raises(SystemExit):
        parser.parse_args(["--images-subfolder", value])

    assert "--images-subfolder" in capsys.readouterr().err


def test_build_settings_should_return_resolved_settings_without_config_file():
    settings = Settings(documents_file="documents.txt")

    with (
        patch("document_retrieval.find_config", return_value=None),
        patch("document_retrieval.load_config") as load_config,
        patch("document_retrieval.resolve_settings", return_value=settings) as resolve_settings,
        patch("document_retrieval.logging.basicConfig") as basic_config,
    ):
        result = build_settings(["--documents_file", "documents.txt"])

    assert result is settings
    load_config.assert_not_called()
    resolve_settings.assert_called_once()
    assert resolve_settings.call_args.args[1] is None
    assert basic_config.call_args.kwargs["level"] == logging.INFO


def test_build_settings_should_load_config_and_known_libraries():
    settings = Settings(documents_file="documents.txt", verbose=True)
    config_path = Path("settings.toml")
    config = {"documents_file": "documents.txt"}

    with (
        patch("document_retrieval.find_config", return_value=config_path),
        patch("document_retrieval.load_config", return_value=config) as load_config,
        patch("document_retrieval.resolve_settings", return_value=settings) as resolve_settings,
        patch("document_retrieval.logging.basicConfig") as basic_config,
    ):
        result = build_settings(["--config", str(config_path)])

    assert result is settings
    assert "Library_DSMO" in load_config.call_args.args[1]
    assert load_config.call_args.args[0] == config_path
    assert resolve_settings.call_args.args[1] is config
    assert basic_config.call_args.kwargs["level"] == logging.DEBUG


def test_build_settings_should_exit_when_documents_file_is_missing():
    with (
        patch("document_retrieval.find_config", return_value=None),
        patch("document_retrieval.resolve_settings", return_value=Settings()),
        patch("document_retrieval.build_parser") as mock_build_parser,
    ):
        mock_build_parser.return_value.parse_args.return_value = Mock(config=None)
        mock_build_parser.return_value.error.side_effect = SystemExit(2)

        with pytest.raises(SystemExit):
            build_settings([])

    mock_build_parser.return_value.error.assert_called_once_with(
        "documents_file must be set with --documents_file or in the config file"
    )


def test_create_output_directory_should_create_nested_directories(tmp_path):
    output_dir = tmp_path / "parent" / "output"
    settings = Settings(output=str(output_dir))

    create_output_directory(settings)

    assert output_dir.is_dir()


def test_create_output_directory_should_allow_existing_directory(tmp_path):
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    settings = Settings(output=str(output_dir))

    create_output_directory(settings)

    assert output_dir.is_dir()


def test_process_documents_should_combine_preprocessing_and_processing_failures():
    settings = Settings()
    libraries = {"first": Mock(), "second": Mock()}
    processing_failure = ("https://example.com/doc", PageDownloadResult(1, 1))

    with patch("document_retrieval.process_libraries", return_value=[processing_failure]) as process_libraries:
        result = process_documents(["https://example.com/failed"], settings, libraries)

    assert result == [("https://example.com/failed", None), processing_failure]
    process_libraries.assert_called_once_with(list(libraries.values()), settings)


def test_process_documents_should_propagate_cancellation():
    with patch("document_retrieval.process_libraries", side_effect=DownloadCancelled):
        with pytest.raises(DownloadCancelled):
            process_documents([], Settings(), {})


def test_log_result_errors_should_log_preprocessing_failure_without_result(caplog):
    with caplog.at_level(logging.WARNING):
        log_result_errors([("https://example.com/failed", None)])

    assert "Some documents failed to process:" in caplog.text
    assert "https://example.com/failed" in caplog.text


def test_log_result_errors_should_log_page_result_counts(caplog):
    with caplog.at_level(logging.WARNING):
        log_result_errors([("https://example.com/doc", PageDownloadResult(8, 1, 1))])

    assert "https://example.com/doc: 8 succeeded, 1 failed, 1 not attempted" in caplog.text


def test_main_should_call_extracted_methods_in_order():
    settings = Settings(documents_file="documents.txt", output="out", pages=["p1"], processes=2)
    libraries = {"library": Mock()}
    failed_documents = [("https://example.com/failed", None)]

    with (
        patch("document_retrieval.build_settings", return_value=settings) as mock_build_settings,
        patch("document_retrieval.create_output_directory") as mock_create_output_directory,
        patch("document_retrieval.preprocess_documents", return_value=(libraries, ["failed"], 1)) as preprocess,
        patch("document_retrieval.process_documents", return_value=failed_documents) as mock_process_documents,
        patch("document_retrieval.log_result_errors") as mock_log_result_errors,
    ):
        calls = Mock()
        for name, mock in (
            ("build_settings", mock_build_settings),
            ("create_output_directory", mock_create_output_directory),
            ("preprocess_documents", preprocess),
            ("process_documents", mock_process_documents),
            ("log_result_errors", mock_log_result_errors),
        ):
            calls.attach_mock(mock, name)

        assert main(["--documents_file", "documents.txt"]) == 1

    assert calls.mock_calls == [
        call.build_settings(["--documents_file", "documents.txt"]),
        call.create_output_directory(settings),
        call.preprocess_documents(
            Path("documents.txt"),
            output_dir="out",
            page_uuids=["p1"],
            processes=2,
            settings=settings,
        ),
        call.process_documents(["failed"], settings, libraries),
        call.log_result_errors(failed_documents),
    ]


def test_main_should_not_process_documents_when_input_is_empty():
    settings = Settings(documents_file="documents.txt")

    with (
        patch("document_retrieval.build_settings", return_value=settings),
        patch("document_retrieval.create_output_directory"),
        patch("document_retrieval.preprocess_documents", return_value=({}, [], 0)),
        patch("document_retrieval.process_documents") as mock_process_documents,
        patch("document_retrieval.log_result_errors") as mock_log_result_errors,
    ):
        assert main([]) == 0

    mock_process_documents.assert_not_called()
    mock_log_result_errors.assert_not_called()


def test_main_should_return_cancellation_exit_code_without_logging_failures():
    settings = Settings(documents_file="documents.txt")
    cancelled = DownloadCancelled(signal.SIGTERM)

    with (
        patch("document_retrieval.build_settings", return_value=settings),
        patch("document_retrieval.create_output_directory"),
        patch("document_retrieval.preprocess_documents", return_value=({}, [], 1)),
        patch("document_retrieval.process_documents", side_effect=cancelled),
        patch("document_retrieval.log_result_errors") as mock_log_result_errors,
    ):
        assert main([]) == 143

    mock_log_result_errors.assert_not_called()
