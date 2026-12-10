"""Shared pytest fixtures for document_retrieval tests."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from threading import Barrier, Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from document_retrieval import process_library_documents
from src.library_models.base.base_library import BaseLibrary


@pytest.fixture
def run_cli(tmp_path):
    """Run the document retrieval CLI with temporary input and configuration files."""
    documents_file = tmp_path / "documents.txt"
    config = tmp_path / "config.toml"
    config.write_text("", encoding="utf-8")
    script = Path(__file__).resolve().parents[1] / "document_retrieval.py"

    def run(contents):
        documents_file.write_text(contents, encoding="utf-8")
        return subprocess.run(
            [
                sys.executable,
                str(script),
                "--config",
                str(config),
                "--documents_file",
                str(documents_file),
                "--output",
                str(tmp_path / "output"),
                "--processes",
                "1",
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )

    return run


@pytest.fixture
def mock_library():
    """Fixture providing a mock library instance."""
    library = Mock()
    library.__class__ = Mock
    library.__str__ = Mock(return_value="MockLibrary")
    library.page_detail_url = "https://example.com/page"
    library.preprocess_document_from_url = Mock()
    library.append_preprocessed_document = Mock()
    return library


@pytest.fixture
def mock_document():
    """Fixture providing a mock document instance."""
    document = Mock()
    document.title = "Test Document"
    document.identifier = "test-uuid"
    document.source_url = "https://example.com/doc"
    return document


@pytest.fixture
def temp_documents_file(tmp_path):
    """Fixture providing a temporary documents file with test URLs."""
    documents_file = tmp_path / "documents.txt"
    documents_file.write_text(
        "https://example.com/doc1\n"
        "# This is a comment\n"
        "https://example.com/doc2\n"
        "   https://example.com/doc3   \n"
        "# Another comment\n"
        "https://example.com/doc4\n"
    )
    return documents_file


@pytest.fixture
def main_env(tmp_path):
    """Fixture isolating main(): processing is mocked and the script directory is a temporary directory."""
    library = Mock()
    library.library_name = "Library_DSMO"
    library.documents = [Mock(source_url="https://example.com/doc")]

    def write_config(content: str, name: str = "document_retrieval.toml") -> Path:
        config_path = tmp_path / name
        config_path.write_text(content, encoding="UTF-8")
        return config_path

    with (
        patch("document_retrieval.SCRIPT_DIR", tmp_path),
        patch("document_retrieval.preprocess_documents", return_value=({"lib": library}, [], 1)) as preprocess,
        patch("document_retrieval.process_library_documents", return_value=[]) as process,
    ):
        yield SimpleNamespace(tmp_path=tmp_path, preprocess=preprocess, process=process, write_config=write_config)


@pytest.fixture
def library_download_env(main_env):
    """Run real library/document loops with synthetic preprocessed documents and pages."""
    config = main_env.write_config(
        'documents_file = "docs.txt"\noutput = "out"\n'
        '[library.Library_DSMO]\ndezoomify_args = ["--dsmo"]\ndownload_delay_min = 2\ndownload_delay_max = 3\n'
        '[library.Library_VSUP]\ndezoomify_args = ["--vsup"]\ndownload_delay_min = 4\ndownload_delay_max = 5\n'
    )
    main_env.process.side_effect = process_library_documents

    def configure(library_count, document_count=2, failed_urls=()):
        libraries = []
        for library_index in range(library_count):
            library_name = (
                ("Library_DSMO", "Library_VSUP")[library_index]
                if library_index < 2
                else f"Library_Test_{library_index}"
            )
            library = Mock(spec=BaseLibrary, library_name=library_name)
            library.documents = []
            library.process_document.side_effect = partial(BaseLibrary.process_document, library)
            for document_index in range(document_count):
                document = Mock(source_url=f"https://example.com/library{library_index}/doc{document_index}")
                document.pages = [
                    Mock(identifier=f"page{page_index}", download=Mock(return_value=True)) for page_index in range(2)
                ]
                library.documents.append(document)
            libraries.append(library)
        main_env.preprocess.return_value = (
            {str(index): library for index, library in enumerate(libraries)},
            list(failed_urls),
            max(1, library_count * document_count + len(failed_urls)),
        )
        return SimpleNamespace(
            libraries=libraries,
            argv=["--config", str(config)],
        )

    return configure


@pytest.fixture
def concurrent_library_download_env(library_download_env, library_count):
    """Synchronize first page attempts and record each library's page completion order."""
    env = library_download_env(library_count)
    env.completed_pages = [[] for _ in env.libraries]
    barrier = Barrier(library_count)

    def download(library_index, document_index, page_index, **kwargs):
        if document_index == page_index == 0:
            barrier.wait(timeout=5)
        env.completed_pages[library_index].append((document_index, page_index))
        return True

    for library_index, library in enumerate(env.libraries):
        for document_index, document in enumerate(library.documents):
            for page_index, page in enumerate(document.pages):
                page.download.side_effect = partial(download, library_index, document_index, page_index)

    return env


@pytest.fixture
def out_of_order_library_download_env(library_download_env):
    """Finish the second library's failed workflow before allowing the first to finish."""
    env = library_download_env(2)
    last_library_finished = Event()
    original_submit = ThreadPoolExecutor.submit
    for library in env.libraries:
        library.documents[0].pages[0].download.return_value = False

    def finish_first_library(**kwargs):
        assert last_library_finished.wait(timeout=5)
        return True

    def submit(executor, function, library, *args):
        future = original_submit(executor, function, library, *args)
        if library is env.libraries[-1]:
            future.add_done_callback(lambda completed: last_library_finished.set())
        return future

    env.libraries[0].documents[-1].pages[-1].download.side_effect = finish_first_library

    with patch("document_retrieval.ThreadPoolExecutor.submit", autospec=True, side_effect=submit):
        yield env
