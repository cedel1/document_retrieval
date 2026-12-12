"""Shared pytest fixtures for document_retrieval tests."""

import json
import logging
import os
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from threading import Barrier, Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
import requests

from document_retrieval import process_library_documents
from src.library_models.base.base_library import BaseLibrary
from src.library_models.dsmo.dsmo_document_page import DSMODocumentPage
from src.library_models.vsup.vsup_document_page import VSUPDocumentPage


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
            delay=delay,
        )

    with patch("src.library_models.base.base_library.random_delay") as delay:
        yield configure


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

    def submit(executor, function, task):
        future = original_submit(executor, function, task)
        if task.args[0] is env.libraries[-1]:
            future.add_done_callback(lambda completed: last_library_finished.set())
        return future

    env.libraries[0].documents[-1].pages[-1].download.side_effect = finish_first_library

    with patch("document_retrieval.ThreadPoolExecutor.submit", autospec=True, side_effect=submit):
        yield env


def _wait_for_download_release(root):
    """Keep test-owned transfers active until the parent explicitly releases them."""
    deadline = time.monotonic() + 15
    while not (root / "release").exists():
        if time.monotonic() >= deadline:
            raise TimeoutError("Test download was not released")
        time.sleep(0.01)


def run_download_signal_cli():
    """Run real CLI orchestration in a subprocess with only preprocessing/I/O replaced."""
    from document_retrieval import main

    root = Path(sys.argv[1])
    stage = sys.argv[2]
    selected_pages = json.loads(sys.argv[3])

    class ProgressLog(logging.Handler):
        def emit(self, record):
            message = record.getMessage()
            if stage == "delay" and message.startswith("Waiting "):
                (root / "ready").touch()
            if message.startswith("Stopping downloads;"):
                (root / "stopping").touch()

    def preprocess(*args, page_uuids=None, **kwargs):
        library = Mock(spec=BaseLibrary, library_name="Library_DSMO")
        page_type = VSUPDocumentPage if stage == "stream" else DSMODocumentPage
        document = Mock(source_url="https://example.com/doc")
        document.pages = [
            page_type(pid, f"https://example.com/doc?page={pid}", "https://example.com/api/", index, str(root / "out"))
            for index, pid in enumerate(page_uuids or ["p1", "p2"], 1)
        ]
        library.documents = [document]
        library.process_document.side_effect = partial(BaseLibrary.process_document, library)
        return {"library": library}, [], 1

    def get(url, **kwargs):
        response = requests.Response()
        response.status_code = 200
        response.url = url
        response._content_consumed = True
        response._content = b'{"type": "image/jpeg"}' if url.endswith("/info/image") else b""
        response.headers["Content-Type"] = "application/json" if url.endswith("/info/image") else "image/jpeg"
        return response

    def chunks(response, chunk_size):
        yield b"first chunk"
        (root / "ready").touch()
        _wait_for_download_release(root)
        yield b"second chunk"

    delay = "60" if stage == "delay" else "0"
    argv = [
        "--config",
        str(root / "config.toml"),
        "--documents_file",
        str(root / "documents.txt"),
        "--output",
        str(root / "out"),
        "--download-delay-min",
        delay,
        "--download-delay-max",
        delay,
        "--dezoomify-path",
        sys.executable,
        "--dezoomify-args",
        str(root / "tool.py"),
    ]
    if selected_pages is not None:
        argv.extend(["--pages", *selected_pages])
    logging.basicConfig(level=logging.INFO)
    logging.getLogger().addHandler(ProgressLog())
    with (
        patch("document_retrieval.preprocess_documents", side_effect=preprocess),
        patch("src.services.http_service.requests.get", side_effect=get),
        patch.object(requests.Response, "iter_content", chunks),
    ):
        sys.exit(main(argv))


@pytest.fixture
def signal_cli(tmp_path):
    """Start an isolated POSIX CLI group and clean up only its owned processes."""
    if os.name == "nt":
        pytest.skip("This integration fixture requires POSIX group signals; Windows signal setup is unit-tested")
    processes = []

    def start(stage, selected_pages=None):
        root = tmp_path / str(len(processes))
        root.mkdir()
        (root / "config.toml").write_text("", encoding="utf-8")
        (root / "documents.txt").write_text("https://example.com/doc\n", encoding="utf-8")
        (root / "tool.py").write_text(
            "import sys, time\n"
            "from pathlib import Path\n"
            "root = Path(__file__).parent\n"
            "(root / 'ready').touch()\n"
            "deadline = time.monotonic() + 15\n"
            "while not (root / 'release').exists():\n"
            "    if time.monotonic() >= deadline:\n"
            "        raise TimeoutError('Test tool was not released')\n"
            "    time.sleep(0.01)\n"
            "Path(sys.argv[-1] + '.jpg').write_bytes(b'tool scan')\n",
            encoding="utf-8",
        )
        command = [
            sys.executable,
            "-c",
            "from test.fixtures import run_download_signal_cli; run_download_signal_cli()",
            str(root),
            stage,
            json.dumps(selected_pages),
        ]
        process = subprocess.Popen(
            command,
            cwd=Path(__file__).resolve().parents[1],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        processes.append((process, root))

        def wait_for_file(name):
            deadline = time.monotonic() + 5
            while not (root / name).exists():
                if process.poll() is not None:
                    raise AssertionError(process.communicate(timeout=5))
                if time.monotonic() >= deadline:
                    raise AssertionError(f"CLI did not report {name}")
                Event().wait(0.01)

        def interrupt(signal_number=signal.SIGINT):
            os.killpg(process.pid, signal_number)

        def finish():
            (root / "release").touch()
            stdout, stderr = process.communicate(timeout=5)
            return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)

        wait_for_file("ready")
        return SimpleNamespace(
            process=process,
            root=root,
            interrupt=interrupt,
            finish=finish,
            wait_for_stop=lambda: wait_for_file("stopping"),
        )

    try:
        yield start
    finally:
        for process, root in processes:
            (root / "release").touch()
            if process.poll() is None:
                process.terminate()
            try:
                process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate(timeout=5)
