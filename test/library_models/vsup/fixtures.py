"""Representative VSUP REST responses and offline library fixtures."""

import json
from unittest.mock import patch

import pytest
import requests

from src.library_models.vsup.vsup_library import VSUPLibrary
from src.library_models.vsup.vsup_document_page import VSUPDocumentPage

DOCUMENT_PID = "uuid:5eb0bdb0-cb8e-410d-9bcd-0250898e834c"
PAGE_PIDS = [
    "uuid:42e40484-d1b7-4432-9306-78361e467f6f",
    "uuid:2ae35309-3695-4990-bfc2-01c85a129b63",
]
API_URL = VSUPLibrary.BASE_LIBRARY_API_URL
DOCUMENT_URL = f"https://www.digitalniknihovna.cz/vsup/view/{DOCUMENT_PID}?page={PAGE_PIDS[0]}"
MODS = b"""<?xml version="1.0" encoding="UTF-8"?>
<mods:modsCollection xmlns:mods="http://www.loc.gov/mods/v3">
  <mods:mods>
    <mods:relatedItem type="series">
      <mods:titleInfo><mods:title>Series title</mods:title></mods:titleInfo>
    </mods:relatedItem>
    <mods:titleInfo type="alternative"><mods:title>Alternative title</mods:title></mods:titleInfo>
    <mods:titleInfo>
      <mods:title>Kamenotisk</mods:title>
      <mods:subTitle>technika tisku</mods:subTitle>
    </mods:titleInfo>
  </mods:mods>
</mods:modsCollection>"""


@pytest.fixture
def http_response():
    """Build real requests responses, keeping JSON parsing and closure behavior realistic."""

    def make_response(data=None, *, content=None, status=200, content_type="application/json"):
        response = requests.Response()
        response.status_code = status
        response.url = "https://example.com/resource"
        response.headers["Content-Type"] = content_type
        response._content = content if content is not None else json.dumps(data).encode("utf-8")
        response._content_consumed = True
        return response

    return make_response


@pytest.fixture
def vsup_pages():
    """Page entries shaped like the live v7 search response, deliberately unordered."""
    return [
        {"pid": PAGE_PIDS[1], "rels_ext_index.sort": 1},
        {"pid": PAGE_PIDS[0], "rels_ext_index.sort": 0},
    ]


@pytest.fixture
def vsup_api(http_response, vsup_pages):
    """Mock only the HTTP boundary; exercise actual factories, getters, and response parsing."""

    def get(url, **kwargs):
        if url.endswith("/search"):
            return http_response({"response": {"docs": vsup_pages, "numFound": len(vsup_pages)}})
        if url.endswith("/metadata/mods"):
            return http_response(content=MODS, content_type="application/xml")
        if url.endswith("/info/image"):
            return http_response({"type": "image/jpeg"})
        if url.endswith("/image"):
            return http_response(content=b"\xff\xd8scan\xff\xd9", content_type="image/jpeg")
        raise AssertionError(f"Unexpected HTTP request: {url}")

    with patch("src.services.http_service.requests.get", side_effect=get) as request:
        yield request


@pytest.fixture
def vsup_library():
    """A fresh VSUP library using its public API endpoint."""
    return VSUPLibrary()


@pytest.fixture
def vsup_document_page(tmp_path):
    """A page whose output directory already exists, as in the document pipeline."""
    return VSUPDocumentPage(PAGE_PIDS[0], DOCUMENT_URL, API_URL, 1, str(tmp_path))
