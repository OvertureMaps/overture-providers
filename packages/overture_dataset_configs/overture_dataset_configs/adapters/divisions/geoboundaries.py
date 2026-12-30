"""geoBoundaries: the download URL and build date come from its current-release API."""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime
from typing import Any

from typing_extensions import override

from overture_dataset_configs.adapters.divisions.base import DivisionSource

# geoBoundaries answers urllib's default User-Agent with 403.
GEOBOUNDARIES_USER_AGENT = "overture-divisions"


class GeoBoundariesSource(DivisionSource):
    """A geoBoundaries GeoJSON file, resolved through its current-release API.

    Args:
        api_url: Current-release API URL for one boundary file.
    """

    def __init__(self, api_url: str) -> None:
        self.api_url = api_url

    def _fetch(self) -> dict[str, Any]:
        request = urllib.request.Request(
            self.api_url, headers={"User-Agent": GEOBOUNDARIES_USER_AGENT}
        )
        with urllib.request.urlopen(request, timeout=30) as resp:
            return json.loads(resp.read())

    @override
    def resolve_url(self) -> str:
        return str(self._fetch()["gjDownloadURL"])

    @override
    def resolve_version(self) -> str:
        build_date = self._fetch()["buildDate"]
        return datetime.strptime(build_date, "%b %d, %Y").strftime("%Y%m%d")
