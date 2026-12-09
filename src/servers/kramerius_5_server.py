"""Server metadata for Kramerius 5 document repositories."""

import re
from typing import Any

from .kramerius_base_server import KrameriusBaseServerType


class Kramerius5ServerType(KrameriusBaseServerType):
    """Concrete server configuration for Kramerius 5 instances."""

    server_version = 5
    document_info_methods: dict[str, dict[str, Any]] = {
        "rest_api": {
            "instance_params": {
                "identifier_pattern": KrameriusBaseServerType.document_identifier_url_pattern,
                "document_api_url": (
                    "search?fl=PID,dostupnost,fedora.model,dc.title,datum_str,dc.creator,rels_ext_index,details,"
                    "dnnt-labels&q=PID:{}&sort=datum_str asc,fedora.model asc,dc.title "
                    "asc&rows=10000&start=0"
                ),
                "document_pages_api_url": (
                    "search?fl=PID,dostupnost,fedora.model,dc.title,dnnt-labels,details,rels_ext_index,model_path&"
                    'q=parent_pid:"{}"&rows=4000&start=0'
                ),
            },
            "page_search": {
                "page_object": ("response", "docs"),
                "page_id": ("PID",),
                "page_number": ("rels_ext_index", [0]),
            },
            "title_search": ["response", "docs", [0], "dc.title"],
            "subtitle_search": ["response", "docs", [0], "details", [0]],
            "part_title_search": ["response", "docs", [0], "dc.title"],
            "part_subtitle_search": ["response", "docs", [0], "details", [0]],
        },
        "dom_selenium": {
            "instance_params": {},
            "page_search": {"name": "div", "id": re.compile(r"page-id-(uuid:[a-f0-9-]+)")},
            "title_search": (
                "//html/body/app-root/main[contains(@class, 'app-wrapper')]/app-book/div[contains(@class, "
                "'app-book-wrapper')]/app-metadata[contains(@class, 'app-book-metadata')]/div/div[contains(@class, "
                "'app-metadata-content')]/h1//text()"
            ),
            "subtitle_search": (
                "//html/body/app-root/main[contains(@class, 'app-wrapper')]/app-book/div[contains(@class, "
                "'app-book-wrapper')]/app-metadata[contains(@class, 'app-book-metadata')]/div/div[contains(@class, "
                "'app-metadata-content')]/h2//text()"
            ),
            "part_title_search": (
                "/html/body/app-root/main/app-book/div/app-metadata/div/div[2]/div[2]/div[1]/app-metadata/div/div"
                "/h1//text()"
            ),
            "part_subtitle_search": (
                "/html/body/app-root/main/app-book/div/app-metadata/div/div[2]/div[2]/div[1]/app-metadata/div/div"
                "/h2//text()"
            ),
        },
    }
