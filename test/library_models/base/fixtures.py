"""Shared fixtures for library model base tests."""

from unittest.mock import patch

import pytest

from src.library_models.base.base_document import BaseDocument
from src.library_models.base.base_document_page import BaseDocumentPage
from src.library_models.base.base_library import BaseLibrary


@pytest.fixture
def page_delay():
    """Record orchestration waits without sleeping in unrelated library tests."""
    with patch("src.library_models.base.base_library.random_delay") as delay:
        yield delay


@pytest.fixture
def concrete_library():
    """A concrete base library for exercising document orchestration."""

    class ConcreteLibrary(BaseLibrary):
        server_urls = ["https://example.com/"]

        def preprocess_document_from_url(
            self, document_url, page_detail_url, output_dir="output", page_uuids=None, allow_insecure=False
        ):
            return {"source_url": document_url, "output_dir": output_dir, "page_uuids": page_uuids}

    return ConcreteLibrary


@pytest.fixture
def dummy_page():
    """A page that records immediate download attempts."""

    class DummyPage:
        def __init__(self):
            self.called = []

        def download(self, dezoomify_path, dezoomify_args, allow_insecure=False):
            self.called.append((dezoomify_path, dezoomify_args, allow_insecure))
            return True

    return DummyPage


@pytest.fixture
def dummy_document(dummy_page):
    """An in-memory document with no filesystem or network work."""

    class DummyDocument:
        def __init__(self):
            self.source_url = "https://example.com/doc"
            self.pages = [dummy_page()]
            self.images_subfolder = None

        def create_properties_file(self, dezoomify_path, dezoomify_args, allow_insecure=False):
            return {
                "dezoomify_path": dezoomify_path,
                "dezoomify_args": dezoomify_args,
                "allow_insecure": allow_insecure,
            }

    return DummyDocument


@pytest.fixture
def concrete_library_with_dummy_document(concrete_library, dummy_document, page_delay):
    """A library/document pair with pacing recorded by the page_delay fixture."""
    return concrete_library("https://example.com/"), dummy_document()


@pytest.fixture
def dummy_page_class():
    """Fixture providing a concrete implementation of BaseDocumentPage for testing."""

    class DummyPage(BaseDocumentPage):
        def __init__(
            self, identifier: str, page_url: str, page_detail_url: str, index: int, output_dir: str = "output"
        ):
            super().__init__(identifier, page_url, page_detail_url, index, output_dir)

        def download(self, dezoomify_path: str = "dezoomify-rs", dezoomify_args=None) -> bool:
            return True

    return DummyPage


@pytest.fixture
def sample_page(dummy_page_class):
    """Fixture providing a page with identifier ``abcd1234`` and index 4 in the ``tmp`` directory."""
    return dummy_page_class("abcd1234", "https://example.com/page", "https://example.com/detail", 4, "tmp")


@pytest.fixture
def first_page(dummy_page_class):
    """Fixture providing the first page (``page-1``) of a document."""
    return dummy_page_class("page-1", "https://example.com/page-1", "https://example.com/detail", 1, "tmp")


@pytest.fixture
def second_page(dummy_page_class):
    """Fixture providing the second page (``page-2``) of a document."""
    return dummy_page_class("page-2", "https://example.com/page-2", "https://example.com/detail", 2, "tmp")


@pytest.fixture
def doc_dir(tmp_path):
    """Fixture providing the (not yet created) output directory of the ``doc-123`` document."""
    return tmp_path / "doc-123"


@pytest.fixture
def document(doc_dir):
    """Fixture providing an empty ``doc-123`` document writing into ``doc_dir``."""
    return BaseDocument("doc-123", output_dir=str(doc_dir))


@pytest.fixture
def print_mock():
    """Fixture replacing ``builtins.print`` with a mock that keeps the test output clean."""
    with patch("builtins.print") as mocked_print:
        yield mocked_print
