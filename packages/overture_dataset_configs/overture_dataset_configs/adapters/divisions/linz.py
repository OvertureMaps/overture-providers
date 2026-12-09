"""LINZ: the version comes from the layer API; the download URL is a pre-signed export link."""

from __future__ import annotations

import http.client
import json
import time
import urllib.parse
import urllib.request
from typing import Any

from overture_core.versioning import parse_iso_version
from typing_extensions import override

from overture_dataset_configs.adapters.divisions.base import DivisionSource

_EXPORT_POLLS = 60
_EXPORT_POLL_INTERVAL_SECONDS = 10
_REDIRECT_STATUSES = (301, 302, 303, 307, 308)


class LinzSource(DivisionSource):
    """A LINZ layer or table, exported as CSV or vector through the Koordinates API.

    For non-spatial tables use ``crs=None`` and ``format_type="table"``.
    Koordinates rejects the export with 400 if ``crs`` is set or if
    ``format_type="vector"`` is used for a table resource.
    """

    def __init__(
        self,
        layer: str,
        exports_api: str,
        api_key: str,
        crs: str | None = "EPSG:4326",
        format_type: str = "vector",
    ) -> None:
        self.layer = layer
        self.exports_api = exports_api
        self.api_key = api_key
        self.crs = crs
        self.format_type = format_type

    @override
    def resolve_version(self) -> str:
        req = urllib.request.Request(
            self.layer, headers={"Authorization": f"key {self.api_key}"}
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read())
        return parse_iso_version(data["published_at"])

    @override
    def resolve_url(self) -> str:
        """Create an export job, poll it, and return the pre-signed S3 URL from its redirect."""
        download_url = self._export_download_url()
        # S3 rejects a request carrying both a pre-signed signature and an
        # Authorization header, so stop at the redirect and return its Location.
        parsed = urllib.parse.urlparse(download_url)
        conn = http.client.HTTPSConnection(parsed.netloc, timeout=30)
        target = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        conn.request("GET", target, headers={"Authorization": f"key {self.api_key}"})
        resp = conn.getresponse()
        if resp.status not in _REDIRECT_STATUSES:
            raise RuntimeError(
                f"Expected a redirect from LINZ download URL but got {resp.status}"
            )
        return str(resp.getheader("Location"))

    def _export_download_url(self) -> str:
        headers = {
            "Authorization": f"key {self.api_key}",
            "Content-Type": "application/json",
        }
        payload_dict: dict[str, Any] = {
            "formats": {self.format_type: "text/csv"},
            "items": [{"item": self.layer}],
        }
        if self.crs is not None:
            payload_dict["crs"] = self.crs
        req = urllib.request.Request(
            self.exports_api,
            data=json.dumps(payload_dict).encode(),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            export_url = json.loads(resp.read())["url"]

        for _ in range(_EXPORT_POLLS):
            time.sleep(_EXPORT_POLL_INTERVAL_SECONDS)
            req = urllib.request.Request(
                export_url, headers={"Authorization": f"key {self.api_key}"}
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                status = json.loads(resp.read())
            if status["state"] == "complete":
                return str(status["download_url"])
            if status["state"] == "error":
                raise RuntimeError(f"LINZ export failed: {status}")
        raise TimeoutError("LINZ export did not complete within 10 minutes")
