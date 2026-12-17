#!/usr/bin/env python3
"""
Document Retrieval Script

This script processes a file containing document URLs and retrieves
all pages for each document. Options can be given on the command line and/or in an optional TOML
config file (see src/settings/settings.py); command-line options always take precedence.
"""

import argparse
import logging
import sys
from concurrent.futures import ThreadPoolExecutor, wait
from contextvars import copy_context
from functools import partial
from multiprocessing.pool import Pool, AsyncResult
from pathlib import Path
from typing import Dict, Optional, Sequence

from pathvalidate.argparse import validate_filepath_arg

from src.helpers.download_control import check_cancelled, download_session
from src.helpers.exceptions import CertificateValidationError, ConfigError, DownloadCancelled
from src.helpers.validators import validate_non_negative_int, validate_positive_int
from src.library_models.base.base_library import BaseLibrary, PageDownloadResult
from src.library_models.factories.library_factory import LibraryFactory
from src.settings.settings import (
    Settings,
    find_config,
    load_config,
    resolve_settings,
    validate_images_subfolder_arg,
)

logger = logging.getLogger(__name__)

SCRIPT_DIR = Path(__file__).resolve().parent


def get_document_urls(documents_file_path: Path):
    """Read document URLs from a file, ignoring comments.

    This function reads a file line by line and yields each line that does not
    start with '#' (treated as a comment). Lines are stripped of leading and
    trailing whitespace before being yielded.

    Args:
        documents_file_path: Path to a text file containing document URLs,
            one per line. Lines starting with '#' are treated as comments
            and ignored.

    Yields:
        str: Document URLs from the file, with whitespace stripped.
    """
    with open(documents_file_path, "r", encoding="UTF-8") as f:
        for line in f:
            if line.strip() and not line.strip().startswith("#"):
                yield line.strip()


def get_library_document(document_url, output_dir, page_uuids, library_class, allow_insecure=False):
    """Preprocess a single document from a URL using the provided library.

    The worker creates its own library instance. Library instances are not
    shared between processes; the parent process owns the final library state.

    Args:
        document_url: URL of the document to preprocess.
        output_dir: Base output directory where preprocessed document data should be written.
        page_uuids: Optional list of page UUIDs to pass-through to preprocessing; if
            supplied, the preprocessing may attach only those pages.
        library_class: The class of the BaseLibrary instance to use for preprocessing the document.
        allow_insecure: Whether certificate validation is disabled for this library.

    Returns:
        tuple: A tuple containing (document, str(library)) where document is the preprocessed
            BaseDocument instance and library is the name of the BaseLibrary instance.

    Raises:
        ValueError: If the document preprocessing fails for the given URL.
    """
    try:
        library = library_class()
        return (
            library.preprocess_document_from_url(
                document_url,
                page_detail_url=library.page_detail_url,
                output_dir=output_dir,
                page_uuids=page_uuids,
                allow_insecure=allow_insecure,
            ),
            str(library),
        )
    except CertificateValidationError:
        raise
    except ValueError as e:
        logger.exception("Failed to create document for URL %s: %s", document_url, e)
        raise


def configure_worker_logging(verbose: bool) -> None:
    """Configure logging in workers started without inherited logging handlers.

    Args:
        verbose: Whether to enable debug logging; otherwise informational logging is used.
    """
    logging.basicConfig(
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        level=logging.DEBUG if verbose else logging.INFO,
    )


def preprocess_documents(
    documents_file_path: Path,
    output_dir: str = "output",
    page_uuids: list[str] | None = None,
    processes: int | None = None,
    settings: Optional[Settings] = None,
) -> tuple[Dict[str, BaseLibrary], list[str], int]:
    """Read a file containing document URLs and build library objects.

    This function reads a newline-separated file of document URLs (ignoring
    lines that start with '#'), determines the correct library implementation
    for each URL using LibraryFactory, preprocesses the document via the
    library-specific preprocessing hook using multiprocessing, and collects
    libraries keyed by their string representation.

    Args:
        documents_file_path: Path to a text file containing one document URL per line.
        output_dir: Base output directory used when preprocessing documents.
        page_uuids: Optional list of page UUIDs to pass-through to preprocessing; if
            supplied, the preprocessing may attach only those pages.
        processes: Number of concurrent processes to use for preprocessing.
        settings: Resolved settings; selects the per-library ``allow_insecure`` value (defaults apply when omitted).

    Returns:
        A tuple ``(libraries, failed_urls, input_count)`` where ``libraries`` maps each library's string
        representation to its instance, ``failed_urls`` contains URLs whose library or document preprocessing
        failed, and ``input_count`` is the number of URLs read from the input file.
    """
    libraries: Dict[str, BaseLibrary] = {}
    failed_urls: list[str] = []
    document_urls = list(get_document_urls(documents_file_path))
    if not document_urls:
        logger.warning("No document URLs found in %s.", documents_file_path)
        return libraries, failed_urls, 0

    with Pool(
        processes=processes, initializer=configure_worker_logging, initargs=(settings.verbose if settings else False,)
    ) as pool:
        results: list[tuple[str, AsyncResult]] = []
        for document_url in document_urls:
            try:
                print(f"Preprocessing {document_url}.")
                library = LibraryFactory.from_url(document_url)
                libraries[str(library)] = library
                results.append(
                    (
                        document_url,
                        pool.apply_async(
                            get_library_document,
                            args=(
                                document_url,
                                output_dir,
                                page_uuids,
                                library.__class__,
                                settings.allow_insecure_for(library.library_name) if settings else False,
                            ),
                        ),
                    )
                )
            except ValueError:
                logger.exception("Failed to create library for URL %s", document_url)
                failed_urls.append(document_url)

        for document_url, result in results:
            try:
                document, library_name = result.get()
                print(
                    f"Appending preprocessed document {document.title} ({document.identifier}) to "
                    f"library {library_name}."
                )
                libraries[library_name].append_preprocessed_document(document)
            except CertificateValidationError:
                failed_urls.append(document_url)
            except (TimeoutError, ValueError):
                logger.exception("Failed to retrieve result:")
                failed_urls.append(document_url)

    return libraries, failed_urls, len(document_urls)


def process_library_documents(
    library: BaseLibrary, additional_args: dict, output_dir: str
) -> list[tuple[str, PageDownloadResult | None]]:
    """Process every document attached to a library.

    Iterates over the preprocessed documents stored in the given BaseLibrary and
    invokes the library-specific process_document hook for each document. Any
    exceptions raised during processing are logged and the document is recorded
    as failed.

    Args:
        library: The BaseLibrary instance whose documents should be processed.
        additional_args: A dictionary of additional arguments to pass through to
            the processing hooks (for example, pages or dezoomify options).
        output_dir: Base output directory where processed artifacts should be
            written.

    Returns:
        A list of ``(source_url, result)`` entries for documents with failed or unattempted pages. ``result`` is
        the page outcome when processing reached page downloads, or ``None`` when an exception prevented it.

    Raises:
        DownloadCancelled: If cancellation is requested before or during document processing.
    """
    failed_documents: list[tuple[str, PageDownloadResult | None]] = []
    for library_document in library.documents:
        check_cancelled()
        try:
            result = library.process_document(library_document, additional_args, output_dir)
            if result.failed or result.unattempted:
                failed_documents.append((library_document.source_url, result))
        except DownloadCancelled:
            raise
        # pylint: disable-next=broad-exception-caught
        except Exception as e:
            logger.exception("Failed to process document %s: %s", library_document.source_url, e)
            failed_documents.append((library_document.source_url, None))

    return failed_documents


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser.

    Options that can also be set in the config file default to ``None`` so that "not given on the command line"
    can be told apart from an explicit value. The real defaults live in ``src/settings/settings.py``.

    Returns:
        The configured argument parser.
    """
    parser = argparse.ArgumentParser(description="Retrieve multiple documents from a file")
    parser.add_argument(
        "--config",
        help="Path to a TOML config file. If omitted, document_retrieval.toml next to this script is used when "
        "it exists. Command-line options override values from the config file.",
    )
    # This file should already exist on the filesystem, created by user:
    # so no need to validate - it either is or is not found
    parser.add_argument(
        "--documents_file",
        help="Path to text file containing document URLs (one per line); required here or in the config file",
    )
    parser.add_argument(
        "--verbose",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Enable verbose (debug) logging; --no-verbose overrides verbose = true from the config file",
    )
    # The default must stay None ("not given on the command line"), not False. Only then can a value from
    # [library.<name>] or the top level of the config file take effect, and an explicit --allow-insecure or
    # --no-allow-insecure be told apart from the absence of the option. The real default (False, i.e. certificates
    # are validated) lives in src/settings/settings.py.
    parser.add_argument(
        "--allow-insecure",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Disable website certificate validation (default: certificates are validated); overrides the config "
        "file, including library tables. --no-allow-insecure re-enables validation over allow_insecure = true",
    )
    parser.add_argument(
        "--processes",
        default=None,
        type=validate_positive_int,
        help="Number of processes for document preprocessing (not library download threads). "
        "The default is to use the same number as processor cores.",
    )
    parser.add_argument("--pages", nargs="+", help="List of page UUIDs to download (overrides automatic discovery)")
    for bound, default in (("min", 1), ("max", 10)):
        parser.add_argument(
            f"--download-delay-{bound}",
            type=validate_non_negative_int,
            help=f"{bound.capitalize()}imum integer seconds before each page attempt (default: {default}); "
            "overrides global and per-library config",
        )
    # this will be most likely created by this script, so validate it
    parser.add_argument(
        "--output", type=validate_filepath_arg, help="Base output directory for downloaded images (default: output)"
    )
    parser.add_argument(
        "--images-subfolder",
        dest="images_subfolder",
        type=validate_images_subfolder_arg,
        help="Name of a subfolder of each document folder that receives the page images (default: images are stored "
        "directly in the document folder); overrides the config file, including library tables",
    )
    parser.add_argument(
        "--dezoomify-path",
        dest="dezoomify_path",
        help="Path to dezoomify-rs executable (default: dezoomify-rs)",
    )
    parser.add_argument(
        "--dezoomify-args",
        dest="dezoomify_args",
        nargs="+",
        action="extend",
        help="Additional arguments to pass to dezoomify-rs; overrides the config file, including library tables",
    )
    return parser


def build_additional_args(settings: Settings, library_name: str) -> dict:
    """Build the additional processing arguments passed to a library.

    Args:
        settings: The resolved settings.
        library_name: ``library_name`` of the library being processed; selects library-specific dezoomify args.

    Returns:
        A dictionary with dezoomify, certificate, image-subfolder and download-delay
        settings, and, when page UUIDs were set, a ``--pages`` entry.
    """
    additional_args: dict = {
        "dezoomify-path": settings.dezoomify_path,
        "dezoomify-args": settings.dezoomify_args_for(library_name),
        "allow-insecure": settings.allow_insecure_for(library_name),
        "images-subfolder": settings.images_subfolder_for(library_name),
        "download-delay-min": settings.download_delay_for(library_name)[0],
        "download-delay-max": settings.download_delay_for(library_name)[1],
    }
    if settings.pages:
        additional_args["--pages"] = settings.pages
    return additional_args


def process_libraries(
    libraries: Sequence[BaseLibrary], settings: Settings
) -> list[tuple[str, PageDownloadResult | None]]:
    """Download the documents of nonempty libraries concurrently.

    One worker is submitted per library containing documents; empty libraries are skipped. Documents within a
    library are processed sequentially, while libraries run in parallel. Results are collected in the original
    library order rather than completion order.

    Args:
        libraries: Libraries whose preprocessed documents should be downloaded.
        settings: Resolved settings used to build per-library processing arguments and locate the output directory.

    Returns:
        Failed document URLs and their page outcomes in library order.

    Raises:
        DownloadCancelled: If the download session is cancelled while submitting or waiting for library workers.
    """
    download_libraries = [library for library in libraries if library.documents]
    if not download_libraries:
        return []

    failed_documents = []
    with download_session() as session, ThreadPoolExecutor(max_workers=len(download_libraries)) as executor:
        results = []
        try:
            for library in download_libraries:
                session.poll()
                if session.cancelled:
                    break
                additional_args = build_additional_args(settings, library.library_name)
                logger.debug("Additional args to pass to %s: %s", library.library_name, additional_args)
                task = partial(process_library_documents, library, additional_args, settings.output)
                results.append(executor.submit(copy_context().run, task))
            pending = set(results)
            while pending:
                session.poll()
                _, pending = wait(pending, timeout=0.1)
            session.poll()
            session.check_cancelled()
            for result in results:
                failed_documents.extend(result.result())
        except BaseException:
            session.cancel()
            raise
    return failed_documents


def build_settings(argv: Optional[Sequence[str]] = None) -> Settings:
    """Build resolved settings from command-line arguments and the optional config file.

    Parses the command line, locates and validates the config file, and merges both using the precedence
    command line > ``[library.<library_name>]`` table > top-level config > defaults. Also configures logging.

    Args:
        argv: Command-line arguments without the program name; ``None`` reads ``sys.argv``.

    Returns:
        The resolved settings with ``documents_file`` set.

    Raises:
        ConfigError: If the config file is missing (when given explicitly), unreadable, or invalid.
        SystemExit: If command-line arguments are invalid or no documents file is configured.
    """
    parser = build_parser()
    args = parser.parse_args(argv)

    known_libraries = [library_class.library_name for library_class in LibraryFactory.library_classes]
    config_path = find_config(args.config, SCRIPT_DIR)
    config = load_config(config_path, known_libraries) if config_path else None
    settings = resolve_settings(args, config)

    logging.basicConfig(
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        level=logging.DEBUG if settings.verbose else logging.INFO,
    )
    if config_path:
        logger.debug("Using config file %s", config_path)
    else:
        logger.debug("No config file found; using command-line options only")

    if not settings.documents_file:
        # parser.error() raises SystemExit with code 2, which is the standard exit code for command-line usage errors
        parser.error("documents_file must be set with --documents_file or in the config file")

    return settings


def create_output_directory(settings: Settings) -> None:
    """Create the configured base output directory if it does not exist.

    Args:
        settings: Resolved settings containing the output directory path.

    Raises:
        OSError: If the output directory cannot be created.
    """
    Path(settings.output).mkdir(parents=True, exist_ok=True)


def process_documents(failed_urls: list, settings: Settings, libraries) -> list[tuple[str, PageDownloadResult | None]]:
    """Process preprocessed documents and collect preprocessing and download failures.

    Args:
        failed_urls: URLs that failed during library creation or document preprocessing.
        settings: Resolved settings used to process the libraries.
        libraries: Mapping of library names to library instances.

    Returns:
        Failed preprocessing URLs paired with ``None``, followed by failures from library processing.

    Raises:
        DownloadCancelled: If library processing is cancelled.
    """
    failed_documents: list[tuple[str, PageDownloadResult | None]] = [(url, None) for url in failed_urls]
    failed_documents.extend(process_libraries(list(libraries.values()), settings))

    return failed_documents


def log_result_errors(failed_documents: list[tuple[str, PageDownloadResult | None]]) -> None:
    """Log a summary of failed documents.

    Args:
        failed_documents: Failed document URLs and their outcomes. ``result`` is ``None`` when processing failed
            before page downloads, otherwise a :class:`PageDownloadResult` with success, failure, and
            unattempted counts.
    """
    logger.warning("Some documents failed to process:")
    for url, result in failed_documents:
        if result is None:
            logger.warning("  %s", url)
        else:
            logger.warning(
                "  %s: %d succeeded, %d failed, %d not attempted",
                url,
                result.succeeded,
                result.failed,
                result.unattempted,
            )


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Main entry point: parse CLI args, merge the optional config file and process multiple documents.

    This script expects a path to a text file containing document URLs (one per
    line). It constructs library objects for each URL, optionally filters pages
    and dezoomify settings through command-line options or the config file, and
    processes libraries concurrently, with documents and pages sequential within
    each library. Settings are resolved with the precedence
    command line > ``[library.<library_name>]`` config table > top-level config > defaults.

    Args:
        argv: Command-line arguments (without the program name); ``None`` reads ``sys.argv``.

    Returns:
        int: Zero for success or empty input; one for failures; 130 for Ctrl+C
            or 143 for catchable SIGTERM during downloads.

    Raises:
        ConfigError: If the config file is missing (when given explicitly) or invalid.
        SystemExit: If no documents file is set on the command line or in the config file.
    """
    # Build settings
    settings = build_settings(argv)  # raises exception or exits if there is an error

    # Create base output directory
    create_output_directory(settings)

    # preprocess documents
    libraries, failed_urls, input_count = preprocess_documents(
        Path(settings.documents_file),
        output_dir=settings.output,
        page_uuids=settings.pages,
        processes=settings.processes,
        settings=settings,
    )

    if not input_count:
        return 0

    # Actually get the preprocessed documents
    try:
        failed_documents = process_documents(failed_urls, settings, libraries)
    except DownloadCancelled as cancelled:
        return cancelled.exit_code

    if failed_documents:
        log_result_errors(failed_documents)
        return 1

    logger.info("All documents processed successfully.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ConfigError as config_error:
        sys.exit(f"Configuration error: {config_error}")
