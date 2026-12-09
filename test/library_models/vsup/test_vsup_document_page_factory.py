"""Tests for VSUPDocumentPageFactory."""

from src.library_models.vsup.vsup_document_page import VSUPDocumentPage
from src.library_models.vsup.vsup_document_page_factory import VSUPDocumentPageFactory
from test.library_models.vsup.fixtures import API_URL, DOCUMENT_URL, PAGE_PIDS


def test_from_uuid_should_build_vsup_page(tmp_path):
    page = VSUPDocumentPageFactory.from_uuid(PAGE_PIDS[0], DOCUMENT_URL, API_URL, 2, str(tmp_path))

    assert isinstance(page, VSUPDocumentPage)
    assert page.identifier == PAGE_PIDS[0]
    assert page.page_url == DOCUMENT_URL
    assert page.page_detail_url == API_URL
    assert page.output_dir == tmp_path
    assert page.index == 2
