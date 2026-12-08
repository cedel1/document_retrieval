"""Shared fixtures for DSMO library model tests."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from src.servers.kramerius_5_server import Kramerius5ServerType
from test.library_models.fixtures import DOCUMENT_URL


@pytest.fixture
def document_url():
    """Fixture providing a sample document URL for testing."""
    return DOCUMENT_URL


@pytest.fixture
def dsmo_library_with_kramerius_5_server(document_url):
    """Fixture providing a library instance with a Kramerius 5 server for testing."""
    library = SimpleNamespace()
    library.server_type = Kramerius5ServerType
    library.page_detail_url = "https://library.example.com/detail"

    with (
        patch.object(Kramerius5ServerType, "get_document_pages", return_value=["page-1", "page-2"]),
        patch.object(Kramerius5ServerType, "get_document_title", return_value=""),
        patch.object(Kramerius5ServerType, "get_document_subtitle", return_value=""),
        patch.object(Kramerius5ServerType, "get_document_part_title", return_value=""),
        patch.object(Kramerius5ServerType, "get_document_part_subtitle", return_value=""),
    ):
        yield library
