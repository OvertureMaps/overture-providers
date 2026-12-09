"""Sources that publish a file with a Last-Modified header; the version is that date."""

from __future__ import annotations

from overture_core.versioning import get_last_modified_version
from typing_extensions import override

from overture_dataset_configs.adapters.divisions.base import DivisionSource


class LastModifiedSource(DivisionSource):
    def __init__(self, url: str) -> None:
        self.url = url

    @override
    def resolve_url(self) -> str:
        return self.url

    @override
    def resolve_version(self) -> str:
        return get_last_modified_version(self.url, fallback_to_today=True)
