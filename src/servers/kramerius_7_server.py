"""REST-only configuration for Kramerius 7 repositories."""

from .kramerius_base_server import KrameriusBaseServerType


class Kramerius7ServerType(KrameriusBaseServerType):
    """Use v7 page discovery and MODS metadata without browser fallback."""

    server_version = 7
    document_info_methods = {
        "kramerius7_rest_api": {
            "instance_params": {
                "identifier_pattern": KrameriusBaseServerType.document_identifier_url_pattern,
            },
            "page_search": {},
            "title_search": "title",
            "subtitle_search": "subTitle",
            "part_title_search": "title",
            "part_subtitle_search": "subTitle",
        }
    }
