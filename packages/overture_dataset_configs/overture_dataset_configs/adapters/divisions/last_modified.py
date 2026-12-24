"""Sources that publish a file with a Last-Modified header; the version is that date."""

from __future__ import annotations

import urllib.request
from datetime import datetime, timezone

from overture_core.versioning import parse_http_last_modified_version
from typing_extensions import override

from overture_dataset_configs.adapters.divisions.base import DivisionSource


class LastModifiedSource(DivisionSource):
    """A file at a fixed URL, versioned by its Last-Modified header.

    The version is today's UTC date when the server sends no header.

    Args:
        url: Download URL.
    """

    def __init__(self, url: str) -> None:
        self.url = url

    @override
    def resolve_url(self) -> str:
        return self.url

    @override
    def resolve_version(self) -> str:
        # Verify TLS: the version decides ingestion, so a forged header must not pass.
        req = urllib.request.Request(self.url, method="HEAD")
        with urllib.request.urlopen(req, timeout=30) as resp:
            last_modified = resp.headers.get("Last-Modified")
        if not last_modified:
            return datetime.now(timezone.utc).strftime("%Y%m%d")
        return parse_http_last_modified_version(last_modified)
